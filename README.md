# 待办 · Windows 桌面助手

待办是一个常驻 Windows 桌面的小工具。点击粉色浮球、点击系统托盘图标或按 **Ctrl + Alt + D** 打开输入面板。按 **Ctrl + Alt + B** 显示或隐藏浮球。浮球隐藏时，打开面板的快捷键会在鼠标所在屏幕的工作区中央打开并聚焦面板。输入事项后按 **Enter** 连续添加，完成时点左侧的圆圈，事项会化为星点散开。

## 项目结构

```text
待办/
├── main.py                 # 应用入口、浮球、待办面板、设置和动画
├── windows.py              # Win32 全局热键、单实例、窗口定位、DPI 和自启动
├── tray.py                 # Windows 系统托盘图标和右键菜单
├── storage.py              # 本地 JSON 读写与原子保存
├── artwork.py              # 高 DPI 浮球、圆角面板及阴影绘制
├── assets/
│   └── todo.ico            # 系统托盘及可执行文件图标
├── requirements.txt        # 运行依赖
├── requirements-build.txt  # 打包依赖
├── README.md
└── dist/
    └── 待办.exe            # 执行打包命令生成
```

## 安装和运行

支持 Windows 10（1703 及以上）和 Windows 11。源码运行建议使用带 Tcl/Tk 的 64 位 Python 3.12。在项目目录运行以下 PowerShell 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

如需无控制台窗口的源码启动，可运行 `.\.venv\Scripts\pythonw.exe main.py`。从面板右上角关闭时，面板和浮球隐藏到托盘。点击托盘图标打开待办，右键托盘可显示或隐藏浮球、打开设置或退出。

## Windows 打包

在目标架构的 Windows 上使用对应架构的 Python 执行以下命令。生成的单文件 `dist\待办.exe` 可直接双击运行。使用 Conda 构建时，先激活对应环境，并确认该环境的 `Library\bin` 已加入 `PATH`，以便 PyInstaller 收集 Tcl/Tk DLL。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --exclude-module numpy --exclude-module setuptools --icon assets/todo.ico --add-data "assets/todo.ico:assets" --name 待办 main.py
```

## 实现说明

- **全局快捷键**。应用用 Win32 `RegisterHotKey` 注册组合，通过 `WM_HOTKEY` 接收消息。打开面板与浮球显隐使用两组可独立修改的快捷键。设置支持 Ctrl、Alt、Shift、Win 与字母、数字或 F1–F11 的组合。注册冲突时显示提示并保留原来的快捷键。保存成功后新组合立即生效。退出时释放注册。 [Microsoft RegisterHotKey 文档](https://learn.microsoft.com/en-us/windows/desktop/api/winuser/nf-winuser-registerhotkey)
- **开机自启动**。设置开关添加或移除当前用户 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下的 `PetalTodo` 值。开关从注册表读取状态，登录后以 `--startup` 参数启动，并应用保存的浮球显隐设置。若移动了程序位置，重新开关一次以更新启动路径。Windows 的“启动应用”也可以独立禁用该条目。 [Microsoft Run 注册表项文档](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys)
- **单实例**。当前登录会话内用命名互斥量选出主进程。再次手动启动时，第二个进程通过命名事件通知主进程打开面板，随即退出。登录自启动遇到已有实例时直接退出。
- **系统托盘**。应用通过 Win32 `Shell_NotifyIcon` 注册通知区域图标，收到任务栏重建消息后重新注册。图标也可能显示在 Windows 的隐藏图标区域。 [Microsoft 任务栏文档](https://learn.microsoft.com/en-us/windows/desktop/shell/taskbar)
- **高 DPI 和多显示器**。窗口使用每显示器 DPI 感知，浮球和面板随所在显示器缩放，并根据其工作区定位。圆形浮球的可见直径为 50 逻辑像素，悬停时为 54 逻辑像素。
- **本地数据**。待办内容、浮球位置、浮球显隐和快捷键写入 `%LOCALAPPDATA%\PetalTodo\state.json`。添加和完成操作即时保存，自启动状态以注册表条目为准。

## 功能与验收

| 功能 | 验收操作与预期结果 |
| --- | --- |
| 浮球与焦点 | 启动后显示浅粉渐变浮球，黑色细边和浅蓝圆点可见。切换到记事本并继续输入，浮球保持置顶。悬停轻微放大，拖动后退出重启，位置应恢复。 |
| 面板开关 | 单击浮球，面板在附近显示，输入框自动聚焦。再次点击浮球、点击桌面其他窗口或按 Esc，面板应收起。 |
| 托盘与退出 | 点击面板右上角关闭按钮或按 Alt+F4，面板和浮球应隐藏。点击托盘图标或按全局快捷键可打开面板。右键托盘选择“退出”可结束应用。 |
| 浮球显隐 | 按 Ctrl+Alt+B 隐藏浮球，再按 Ctrl+Alt+D。面板应在鼠标所在屏幕的工作区中央显示，光标落在输入框，浮球保持隐藏。再次按 Ctrl+Alt+B 应在原位置显示浮球。用快捷键或托盘菜单隐藏后，重启应用应记住隐藏状态。 |
| 连续添加 | 输入带首尾空格的内容并按 Enter，列表显示去掉首尾空白的事项，同时清空输入框且保持焦点。只输入空白时列表不变。 |
| 完成动效 | 点击事项左侧圆圈，事项淡出，星点散开，行收缩。重启后已完成事项不应重新出现。 |
| 空列表与滚动 | 清空事项后显示“暂无待办”。连续添加多条或输入长文本，长文本换行，列表达到高度上限后可用滚轮或右侧滚动条滚动。 |
| 全局快捷键 | 在其他应用中按 Ctrl+Alt+D，面板出现且输入框聚焦。在设置中选择修饰键时，选中的复选框显示勾号。保存并试用新组合，尝试已占用的组合时应看到提示，原组合仍有效。 |
| 登录自启动 | 打开设置中的“开机自启动”，重启应用后开关仍为开启。退出 Windows 后重新登录，应用自行启动并应用保存的浮球显隐设置。关掉开关并再次登录，应用不再自动启动。 |
| 单实例 | 应用运行时再次启动同一个程序，应打开原实例的待办面板，桌面仍只有一个浮球。 |
| 高 DPI | 在 Windows 显示设置中使用 150% 或 200% 缩放。验证文字和圆形边缘清晰，双屏缩放比例不同时把浮球拖到另一屏，面板应在目标屏显示且不被裁出工作区。 |
