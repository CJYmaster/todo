"""Todo entry point and desktop UI."""

from dataclasses import dataclass
from math import cos, sin, tau
import sys
import time
import tkinter as tk
from tkinter import font, messagebox, ttk

from PIL import ImageTk

import windows as win
from artwork import BLUE, INK, MUTED, PANEL, TRANSPARENT, ball_image, control_icon, panel_image, rounded
from storage import DEFAULT_BALL_HOTKEY, DEFAULT_HOTKEY, Storage
from tray import Tray

WHITE = "#fffbfd"
BLUE_INK = "#426887"
APP_NAME = "待办"
SHORTCUT_DEFAULTS = {"hotkey": DEFAULT_HOTKEY, "ball_hotkey": DEFAULT_BALL_HOTKEY}


@dataclass(eq=False)
class Todo:
    text: str
    deleted_at: float | None = None


def fade(color, progress):
    first = bytes.fromhex(color[1:])
    last = bytes.fromhex(PANEL[1:])
    return "#" + bytes(round(a + (b-a) * progress) for a, b in zip(first, last)).hex()


def clamp(value, minimum, maximum):
    return max(minimum, min(value, maximum))


class TodoApp:
    def __init__(self, root, instance, storage):
        self.root, self.instance, self.storage = root, instance, storage
        self.todos = [Todo(text) for text in storage.state["todos"]]
        self.shortcuts = {}
        for action, default in SHORTCUT_DEFAULTS.items():
            saved = storage.state.get(action)
            self.shortcuts[action] = saved if win.valid_hotkey(saved) else default
        self.panel_open = self.settings = self.hover = False
        self.drag = None
        self.ball_dpi = self.dpi = 96
        self.work = None
        self.offset = self.content_height = 0
        self.draft = tk.StringVar(root)
        self.measurements = {}
        self.check_images = {}
        self.animation = None
        self.focus_deadline = 0
        self.was_pressed = False

        root.withdraw()
        self.ball = self.floating(win.WINDOW_NAME)
        self.ball.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.ball_canvas = tk.Canvas(self.ball, bg=TRANSPARENT, highlightthickness=0)
        self.ball_canvas.pack(fill="both", expand=True)
        self.ball_canvas.bind("<Enter>", lambda event: self.set_hover(True))
        self.ball_canvas.bind("<Leave>", lambda event: self.set_hover(False))
        self.ball_canvas.bind("<ButtonPress-1>", self.press_ball)
        self.ball_canvas.bind("<B1-Motion>", self.drag_ball)
        self.ball_canvas.bind("<ButtonRelease-1>", self.release_ball)
        menu = tk.Menu(self.ball, tearoff=False, bg=WHITE, fg=INK, activebackground="#f8d9ea")
        menu.add_command(label="打开待办", command=self.show_todos)
        menu.add_command(label="设置", command=self.show_settings)
        menu.add_command(label="隐藏浮球", command=self.toggle_ball)
        menu.add_separator()
        menu.add_command(label="退出", command=self.close)
        self.ball_canvas.bind("<Button-3>", lambda event: menu.tk_popup(event.x_root, event.y_root))

        self.panel = self.floating(APP_NAME)
        self.panel.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.panel.bind("<Alt-F4>", self.hide_to_tray)
        self.panel.bind("<Escape>", lambda event: self.show_todos() if self.settings else self.hide())
        self.panel.bind("<MouseWheel>", self.wheel)
        self.panel_canvas = tk.Canvas(self.panel, bg=TRANSPARENT, highlightthickness=0)
        self.panel_canvas.pack(fill="both", expand=True)
        self.ball.geometry("70x70+0+0")
        self.ball.update_idletasks()
        self.ball_handle = win.handle(self.ball)
        self.panel.update_idletasks()
        self.panel_handle = win.handle(self.panel)
        win.prevent_activation(self.ball_handle)
        self.tray = Tray(self.ball_handle, APP_NAME)
        self.hotkeys = win.Hotkeys(self.ball_handle, self.shortcuts, self.tray.on_message)
        for action, shortcut in self.shortcuts.items():
            self.hotkeys.update(action, shortcut)

        saved = storage.state.get("position")
        if not (isinstance(saved, list) and len(saved) == 2
                and all(type(value) is int and -100000 < value < 100000 for value in saved)):
            point = win.mouse()
            (_, top, right, bottom), dpi = win.desktop_at(point.x, point.y)
            saved = [right - round(92 * dpi / 96), max(top, bottom - round(154 * dpi / 96))]
        self.move_ball(*saved)
        if storage.state.get("ball_visible") is not False or (
            not self.tray.present and "hotkey" not in self.hotkeys.registered
        ):
            self.show_ball()
        self.poll_timer = self.root.after(25, self.poll)

    def floating(self, title):
        window = tk.Toplevel(self.root, bg=TRANSPARENT)
        window.withdraw()
        window.title(title)
        window.overrideredirect(True)
        window.attributes("-topmost", True, "-transparentcolor", TRANSPARENT)
        return window

    def px(self, logical):
        return round(logical * self.dpi / 96)

    def ball_px(self, logical):
        return round(logical * self.ball_dpi / 96)

    def typeface(self, size, weight="normal"):
        return font.Font(root=self.root, family="Microsoft YaHei UI",
                         size=-self.px(size), weight=weight)

    def move_ball(self, x, y):
        (left, top, right, bottom), dpi = win.desktop_at(
            x + self.ball_px(35), y + self.ball_px(35)
        )
        self.ball_dpi, self.ball_work = dpi, (left, top, right, bottom)
        size = self.ball_px(70)
        self.x = clamp(x, left, right - size)
        self.y = clamp(y, top, bottom - size)
        win.position(self.ball_handle, self.x, self.y, size, size)
        self.paint_ball()

    def paint_ball(self):
        size = self.ball_px(70)
        if getattr(self, "ball_art", None) == (size, self.hover):
            return
        self.ball_art = size, self.hover
        self.ball_photo = ImageTk.PhotoImage(ball_image(size, self.hover), master=self.root)
        self.ball_canvas.delete("all")
        self.ball_canvas.create_image(0, 0, image=self.ball_photo, anchor="nw")

    def set_hover(self, hover):
        self.hover = hover
        self.ball_canvas.configure(cursor="hand2" if hover else "")
        self.paint_ball()

    def press_ball(self, _event):
        point = win.mouse()
        self.drag = (point.x, point.y, self.x, self.y)
        self.dragging = False

    def drag_ball(self, _event):
        if self.drag is None:
            return
        start_x, start_y, x, y = self.drag
        point = win.mouse()
        dx, dy = point.x - start_x, point.y - start_y
        if max(abs(dx), abs(dy)) >= self.ball_px(4) or self.dragging:
            self.dragging = True
            self.hide()
            self.move_ball(x + dx, y + dy)

    def release_ball(self, _event):
        if self.drag is None:
            return
        self.drag = None
        if self.dragging:
            self.save(position=[self.x, self.y])
        elif self.panel_open:
            self.hide()
        else:
            self.show_todos()

    def poll(self):
        for action in self.hotkeys.requested():
            if action == "hotkey":
                self.show_todos()
            elif action == "ball_hotkey":
                self.toggle_ball()
        if self.instance.requested():
            self.show_todos()
        tray_event = self.tray.requested()
        if tray_event and tray_event[0] == "menu":
            selected = self.tray.menu(tray_event[1], self.ball_visible())
            if selected == 3:
                self.close()
                return
            if selected == 1:
                self.open_from_tray()
            elif selected == 2:
                self.show_settings()
            elif selected == 4:
                self.toggle_ball()
        if tray_event and tray_event[0] == "open":
            self.open_from_tray()
        pressed = any(win.key_state(key) & 0x8000 for key in (1, 2, 4))
        if self.panel_open and time.monotonic() > self.focus_deadline:
            current = win.foreground()
            popup_open = self.settings and any(
                picker.instate(["pressed"]) for _, picker, _ in self.shortcut_editors.values()
            )
            if current == self.panel_handle:
                self.had_focus = True
            if not popup_open and pressed and not self.was_pressed:
                target = win.window_at(win.mouse())
                if target and win.ancestor(target, 2) not in (self.ball_handle, self.panel_handle):
                    self.hide()
            elif not popup_open and self.had_focus and current not in (self.ball_handle, self.panel_handle):
                self.hide()
        self.was_pressed = pressed
        self.poll_timer = self.root.after(25, self.poll)

    def show_todos(self):
        self.show(False)

    def show_settings(self):
        self.show(True)

    def ball_visible(self):
        return self.ball.state() != "withdrawn"

    def show_ball(self):
        if self.ball.state() == "withdrawn":
            self.ball.deiconify()
            self.move_ball(self.x, self.y)

    def toggle_ball(self):
        visible = not self.ball_visible()
        if not self.save(ball_visible=visible):
            return
        if visible:
            self.show_ball()
        else:
            self.drag = None
            self.ball.withdraw()
        if self.panel_open:
            self.show(self.settings)

    def open_from_tray(self):
        if self.storage.state.get("ball_visible") is not False:
            self.show_ball()
        self.show_todos()

    def show(self, settings):
        if self.ball_visible():
            work, dpi = self.ball_work, self.ball_dpi
        else:
            point = win.mouse()
            work, dpi = win.desktop_at(point.x, point.y)
        rebuild = (not self.panel_open or settings != self.settings
                   or (work, dpi) != (self.work, self.dpi))
        self.work, self.dpi = work, dpi
        self.settings = settings
        self.panel_open = True
        self.had_focus = False
        self.focus_deadline = time.monotonic() + 0.22
        if rebuild:
            self.build_panel()
        self.panel.deiconify()
        self.panel.update_idletasks()
        self.position_panel()
        win.activate(self.panel_handle)
        (self.shortcut_editors["hotkey"][1] if self.settings else self.entry).focus_force()

    def hide(self):
        if self.panel_open:
            self.panel_open = False
            self.panel.withdraw()

    def hide_to_tray(self, _event=None):
        self.hide()
        if self.tray.present:
            self.ball.withdraw()
        return "break"

    def save(self, **changes):
        try:
            self.storage.save(**changes)
        except OSError as error:
            messagebox.showerror(APP_NAME, f"无法保存数据。\n{error}", parent=self.panel if self.panel_open else self.ball)
            return False
        return True

    def build_panel(self):
        canvas = self.panel_canvas
        for child in canvas.winfo_children():
            child.destroy()
        canvas.delete("all")
        self.background = canvas.create_image(0, 0, anchor="nw")
        self.body_font = self.typeface(14)
        self.small_font = self.typeface(12)
        self.title_font = self.typeface(20, "bold")
        self.measurements.clear()
        self.width = min(self.px(368), self.work[2] - self.work[0])
        canvas.create_text(self.px(30), self.px(34), anchor="nw",
                           text="设置" if self.settings else APP_NAME,
                           font=self.title_font, fill=INK)
        self.header_images = []
        self.header_button("close", self.width-self.px(29), self.hide_to_tray)
        self.header_button("back" if self.settings else "gear", self.width-self.px(64),
                           self.show_todos if self.settings else self.show_settings)
        canvas.configure(cursor="")
        if self.settings:
            self.build_settings()
        else:
            self.build_todos()

    def header_button(self, name, right, command):
        canvas, p = self.panel_canvas, self.px
        hit_area = canvas.create_oval(right-p(30), p(31), right, p(61), fill=PANEL,
                                      outline="", tags=name)
        picture = ImageTk.PhotoImage(control_icon(p(18), name), master=self.root)
        self.header_images.append(picture)
        canvas.create_image(right-p(15), p(46), image=picture, tags=name)
        canvas.tag_bind(name, "<Button-1>", lambda event: command())

        def hover(active):
            canvas.itemconfigure(hit_area, fill="#f9ddea" if active else PANEL)
            canvas.configure(cursor="hand2" if active else "")

        canvas.tag_bind(name, "<Enter>", lambda event: hover(True))
        canvas.tag_bind(name, "<Leave>", lambda event: hover(False))

    def build_todos(self):
        canvas, p = self.panel_canvas, self.px
        self.entry = tk.Entry(canvas, textvariable=self.draft, bg=WHITE, fg=INK,
                              insertbackground=INK, relief="flat", borderwidth=0,
                              font=self.body_font, selectbackground=BLUE, selectforeground=INK)
        self.entry.bind("<Return>", self.add)
        self.entry.bind("<KP_Enter>", self.add)
        right = self.width - p(30)
        self.entry_photo = ImageTk.PhotoImage(
            rounded(right-p(30), p(44), p(12), WHITE, "#e9bfd6"), master=self.root
        )
        canvas.create_image(p(30), p(76), anchor="nw", image=self.entry_photo)
        canvas.create_window(p(42), p(98), anchor="w", window=self.entry,
                             width=right - p(108), height=p(34))
        self.input_hint = canvas.create_text(right-p(11), p(98), anchor="e",
                                             text="↵ 添加", fill=MUTED, font=self.small_font)
        canvas.tag_bind(self.input_hint, "<Button-1>", self.add)
        self.summary = canvas.create_text(p(30), p(139), anchor="nw", fill=MUTED, font=self.small_font)
        self.shortcut = canvas.create_text(right, p(139), anchor="ne", fill=BLUE_INK,
                                           font=self.small_font)
        self.list_view = tk.Canvas(canvas, bg=PANEL, highlightthickness=0)
        self.list_window = canvas.create_window(p(30), p(166), anchor="nw", window=self.list_view)
        self.list_view.bind("<Button-1>", self.list_click)
        self.list_view.bind("<B1-Motion>", self.scroll_drag)
        self.list_view.bind("<Motion>", self.list_hover)
        self.render_list()

    def build_settings(self):
        canvas, p = self.panel_canvas, self.px
        self.style = ttk.Style(self.panel)
        self.style.theme_use("clam")
        self.style.configure("Petal.TCombobox", fieldbackground=WHITE, background="#f9ddea",
                             foreground=INK, padding=p(5), arrowcolor=INK,
                             selectbackground=WHITE, selectforeground=INK)
        self.style.map("Petal.TCombobox", fieldbackground=[("readonly", WHITE)],
                       foreground=[("readonly", INK)])
        self.configure_checkboxes()
        self.style.configure("Petal.TButton", font=self.body_font, background="#f8d8e8",
                             foreground=INK, padding=(p(12), p(6)))
        self.style.map("Petal.TButton", background=[("active", "#f4c8df")])

        self.shortcut_editors = {
            "hotkey": self.build_hotkey_editor("hotkey", "打开待办面板", 78),
            "ball_hotkey": self.build_hotkey_editor("ball_hotkey", "显示 / 隐藏浮球", 213),
        }
        canvas.create_line(p(30), p(199), self.width-p(30), p(199), fill="#eed2e1")
        canvas.create_line(p(30), p(334), self.width-p(30), p(334), fill="#eed2e1")
        self.autostart = tk.BooleanVar(self.panel)
        try:
            self.autostart.set(win.startup_enabled())
        except OSError:
            self.autostart.set(False)
        toggle = ttk.Checkbutton(canvas, text="开机自启动", variable=self.autostart,
                                 command=self.change_startup, style="Todo.TCheckbutton")
        canvas.create_window(p(30), p(349), window=toggle, anchor="nw")
        self.resize_panel(p(396))

    def build_hotkey_editor(self, action, title, top):
        canvas, p = self.panel_canvas, self.px
        canvas.create_text(p(30), p(top), text=title, font=self.body_font, fill=INK, anchor="nw")
        *mods, key = self.shortcuts[action].split("+")
        modifiers = {}
        for number, label in enumerate(win.MODIFIERS):
            variable = tk.BooleanVar(self.panel, value=label in mods)
            modifiers[label] = variable
            check = ttk.Checkbutton(canvas, text=label, variable=variable, style="Todo.TCheckbutton")
            canvas.create_window(p(29 + number * 65), p(top+29), window=check, anchor="nw")
        picker = ttk.Combobox(canvas, values=win.KEYS, state="readonly",
                              width=5, font=self.body_font, style="Petal.TCombobox")
        picker.set(key)
        canvas.create_window(p(30), p(top+59), window=picker, anchor="nw")
        button = ttk.Button(canvas, text="保存快捷键", style="Petal.TButton",
                            command=lambda: self.change_hotkey(action))
        canvas.create_window(self.width-p(30), p(top+59), window=button, anchor="ne")
        warning = "" if action in self.hotkeys.registered else "快捷键被占用，请选择其他组合。"
        status = canvas.create_text(p(30), p(top+99), anchor="nw", fill=MUTED,
                                    font=self.small_font, text=warning)
        return modifiers, picker, status

    def configure_checkboxes(self):
        size = self.px(15)
        element = f"Todo{size}.Checkbutton.indicator"
        if size not in self.check_images:
            images = [ImageTk.PhotoImage(control_icon(size, kind), master=self.root)
                      for kind in ("unchecked", "checked")]
            self.check_images[size] = images
            self.style.element_create(element, "image", images[0], ("selected", images[1]),
                                      padding=(0, 0, self.px(4), 0), sticky="w")
        self.style.layout("Todo.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                (element, {"side": "left", "sticky": "w"}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Checkbutton.label", {"sticky": "w"}),
                ]}),
            ]}),
        ])
        self.style.configure("Todo.TCheckbutton", background=PANEL, foreground=INK, font=self.small_font)
        self.style.map("Todo.TCheckbutton", background=[("active", PANEL)])

    def change_hotkey(self, action):
        modifiers, picker, feedback = self.shortcut_editors[action]
        value = "+".join([name for name, enabled in modifiers.items() if enabled.get()]
                         + [picker.get()])
        if not win.valid_hotkey(value):
            status = "请选择至少一个修饰键。"
        else:
            updated = self.hotkeys.update(action, value, lambda: self.save(**{action: value}))
            if updated:
                self.shortcuts[action] = value
                status = f"已保存  {value}"
            elif updated is False:
                status = "此组合被占用或受 Windows 保留。"
            else:
                status = "无法保存快捷键。"
        self.panel_canvas.itemconfigure(feedback, text=status)

    def change_startup(self):
        enabled = self.autostart.get()
        try:
            win.set_startup(enabled)
        except OSError as error:
            self.autostart.set(not enabled)
            messagebox.showerror(APP_NAME, f"无法更新开机自启动。\n{error}", parent=self.panel)

    def resize_panel(self, height):
        dimensions = self.width, height, self.dpi
        self.height = height
        if getattr(self, "panel_art", None) != dimensions:
            self.panel_art = dimensions
            self.panel_photo = ImageTk.PhotoImage(panel_image(*dimensions), master=self.root)
        self.panel_canvas.itemconfigure(self.background, image=self.panel_photo)
        if self.panel.state() != "withdrawn":
            self.position_panel()

    def position_panel(self):
        p = self.px
        left, top, right, bottom = self.work
        if self.ball_visible():
            x = self.x-self.width+p(4) if self.x+p(66)+self.width > right else self.x+p(66)
            y = self.y+p(4)
        else:
            x = left + (right-left-self.width)//2
            y = top + (bottom-top-self.height)//2
        win.position(self.panel_handle, clamp(x, left, right-self.width),
                     clamp(y, top, bottom-self.height), self.width, self.height)

    def add(self, _event):
        text = self.draft.get().strip()
        if text and self.save(todos=self.active_texts() + [text]):
            self.todos.append(Todo(text))
            self.render_list()
            self.offset = max(0, self.content_height - self.viewport)
            self.render_list()
            self.draft.set("")
        self.entry.focus_set()
        return "break"

    def active_texts(self, omit=None):
        return [row.text for row in self.todos if row.deleted_at is None and row is not omit]

    def list_click(self, event):
        if self.content_height > self.viewport and event.x >= self.list_width-self.px(10):
            self.scroll_drag(event)
            return
        for row, x, y in self.hitboxes:
            if abs(event.x-x) <= self.px(15) and abs(event.y-y) <= self.px(15):
                if self.save(todos=self.active_texts(omit=row)):
                    row.deleted_at = time.monotonic()
                    self.render_list()
                    self.entry.focus_set()
                break

    def list_hover(self, event):
        target = any(abs(event.x-x) <= self.px(15) and abs(event.y-y) <= self.px(15)
                     for _, x, y in self.hitboxes)
        self.list_view.configure(cursor="hand2" if target else "")

    def scroll_drag(self, event):
        if event.x >= self.list_width-self.px(10) and self.content_height > self.viewport:
            self.offset = round(clamp(event.y / self.viewport, 0, 1)
                                * (self.content_height - self.viewport))
            self.render_list()

    def wheel(self, event):
        if self.panel_open and not self.settings and self.content_height > self.viewport:
            delta = max(1, abs(event.delta) // 120) * self.px(46)
            self.offset += -delta if event.delta > 0 else delta
            self.render_list()
            return "break"

    def text_height(self, text, width):
        key = text, width
        if key not in self.measurements:
            item = self.list_view.create_text(0, 0, anchor="nw", text=text,
                                              font=self.body_font, width=width)
            _, top, _, bottom = self.list_view.bbox(item)
            self.list_view.delete(item)
            self.measurements[key] = bottom - top
        return self.measurements[key]

    def render_list(self):
        if self.animation is not None:
            self.root.after_cancel(self.animation)
            self.animation = None
        if not self.panel_open or self.settings:
            return
        now, p = time.monotonic(), self.px
        self.todos = [row for row in self.todos if row.deleted_at is None or now-row.deleted_at < 0.46]
        self.list_width = self.width - p(60)
        text_width = self.list_width - p(56)
        rows = []
        total = 0
        for row in self.todos:
            progress = 0 if row.deleted_at is None else clamp((now-row.deleted_at)/0.46, 0, 1)
            height = max(p(48), self.text_height(row.text, text_width) + p(20))
            collapse = 1 - clamp((progress - 0.48) / 0.52, 0, 1)
            rows.append((row, total, height, progress))
            total += round(height * collapse)
        self.content_height = total
        maximum = min(p(320), max(p(80), self.work[3]-self.work[1]-p(198)))
        animating = any(row.deleted_at is not None for row in self.todos)
        viewport = clamp(total, p(84), maximum)
        self.viewport = max(viewport, min(maximum, getattr(self, "viewport", viewport))) if animating else viewport
        self.offset = clamp(self.offset, 0, max(0, total-self.viewport))
        self.panel_canvas.itemconfigure(self.list_window, width=self.list_width, height=self.viewport)
        self.resize_panel(p(194)+self.viewport)
        canvas = self.list_view
        canvas.delete("all")
        self.hitboxes = []
        if not rows:
            canvas.create_text(self.list_width//2, p(38), anchor="center", text="暂无待办",
                               font=self.body_font, fill=MUTED)
        for row, y, height, progress in rows:
            y -= self.offset
            if y+height < 0 or y-p(34) > self.viewport:
                continue
            self.draw_row(row, y, height, progress, text_width)
        if total > self.viewport:
            bar_height = max(p(19), round(self.viewport*self.viewport / total))
            bar_y = (self.viewport-bar_height) * self.offset / (total-self.viewport)
            canvas.create_rectangle(self.list_width-p(5), bar_y, self.list_width-p(2),
                                    bar_y+bar_height, fill="#d4a8c3", outline="")
        count = sum(row.deleted_at is None for row in self.todos)
        self.panel_canvas.itemconfigure(self.summary, text=f"{count} 项待办")
        self.panel_canvas.itemconfigure(
            self.shortcut, text=self.shortcuts["hotkey"] if "hotkey" in self.hotkeys.registered else "快捷键未启用")
        if animating:
            self.animation = self.root.after(17, self.render_list)

    def draw_row(self, row, y, height, progress, text_width):
        canvas, p = self.list_view, self.px
        x, center = p(22), y + p(23)
        opacity = min(1, progress * 2)
        if opacity < 1:
            color = fade(WHITE, opacity)
            radius = min(p(10), (height-p(7))//2)
            left, right, top, bottom = p(1), self.list_width-p(11), y+p(2), y+height-p(5)
            canvas.create_polygon(
                left, top+radius, left, top, left+radius, top, right-radius, top,
                right, top, right, top+radius, right, bottom-radius, right, bottom,
                right-radius, bottom, left+radius, bottom, left, bottom, left, bottom-radius,
                smooth=True, fill=color,
            )
            radius = p(10) * (1 - 0.4 * progress)
            canvas.create_oval(x-radius, center-radius, x+radius, center+radius,
                               outline=fade("#80b6df", opacity), width=p(2))
            canvas.create_text(p(43)+p(14)*progress, y+p(12), text=row.text, anchor="nw",
                               font=self.body_font, fill=fade(INK, opacity), width=text_width)
        if row.deleted_at is None:
            self.hitboxes.append((row, x, center))
            return
        for index in range(9):
            angle = tau * index / 9 - 1.2
            distance = p(13 + (index % 4) * 5) * (1-(1-progress)**2)
            sx = x + cos(angle) * distance + p(3)*progress
            sy = center + sin(angle) * distance + p(17)*progress**2
            radius = p(3 + index % 3) * (1-progress)
            color = fade(("#d683b1", "#75aad7", "#b092ce")[index % 3], progress)
            canvas.create_polygon(sx, sy-radius*1.5, sx+radius, sy,
                                  sx, sy+radius*1.5, sx-radius, sy, fill=color)

    def close(self):
        self.root.after_cancel(self.poll_timer)
        if self.animation is not None:
            self.root.after_cancel(self.animation)
        self.tray.close()
        self.hotkeys.close()
        self.root.destroy()


def main():
    win.enable_dpi()
    instance = win.Instance("--startup" in sys.argv)
    try:
        if not instance.primary:
            return
        root = tk.Tk()
        root.withdraw()
        try:
            storage = Storage()
        except (OSError, ValueError) as error:
            messagebox.showerror(APP_NAME, f"无法读取本地待办数据。\n{error}", parent=root)
            root.destroy()
            return
        TodoApp(root, instance, storage)
        root.mainloop()
    finally:
        instance.close()


if __name__ == "__main__":
    main()
