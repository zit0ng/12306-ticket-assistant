> 📢 **使用中如果出现问题（比如脚本失效），请第一时间在 [Issues](https://github.com/zit0ng/12306-ticket-assistant/issues) 留言。**

# 12306 抢票助手（Playwright + Tkinter）

**[⬇️ 点击直接下载 Windows 版 12306TicketAssistant.exe](https://github.com/zit0ng/12306-ticket-assistant/releases/latest/download/12306TicketAssistant.exe)**（无需安装 Python，默认管理员启动）

[GitHub 仓库](https://github.com/zit0ng/12306-ticket-assistant) · [Releases](https://github.com/zit0ng/12306-ticket-assistant/releases)

在开售瞬间用脚本代替手速：自动查余票 → 点击“预订” → 在确认订单页勾选乘车人、选席别 → 提交订单。
滑块/安全验证需要你在浏览器里手动完成，支付需要你手动完成。

> 示例配置与截图里的乘车人“奶龙”、站点和车次都是演示数据，换成自己的行程即可。

> 建议组合用法：**开售那一秒用本脚本抢；没抢到立刻在 12306 App 提交候补兜底。** 官方公布的候补兑现成功率在 70% 以上（见文末来源）。

## 直接运行（Windows，无需 Python）

点击 **[直接下载最新版 12306TicketAssistant.exe](https://github.com/zit0ng/12306-ticket-assistant/releases/latest/download/12306TicketAssistant.exe)**（或到 [Releases](https://github.com/zit0ng/12306-ticket-assistant/releases) 选择历史版本），双击即可使用：

- 单文件 exe 已内置 Python 解释器和 Playwright 驱动，目标电脑**不需要安装 Python、Playwright 或任何浏览器驱动**。
- 浏览器使用电脑自带的 **Chrome 或 Edge**（Windows 10/11 默认自带 Edge）；首次启动需要等待几秒解包。
- exe 带有管理员权限清单，启动时会弹出 UAC 提示，点“是”即以管理员身份运行。
- 配置 `config.json`、登录态 `browser_data/`、缓存 `cache/` 都生成在 exe 所在目录；首次运行没有 `config.json` 时自动使用内置示例配置。
- 仓库的 `dist/` 目录也会保留本地打包出来的 exe（打包产物不提交到 git）。

## 文件

| 文件 | 说明 |
| --- | --- |
| `12306TicketAssistant.exe` | **Windows 单文件程序**（Releases 下载；无需 Python；默认管理员启动） |
| `12306_ui.py` / `12306_ui.bat` / `ui_main.py` | 源码方式启动图形界面（`ui_main.py` 是实现） |
| `12306_grab.py` / `grab_core.py` | 命令行入口与核心实现（`12306_grab.py` 调用 `grab_core.py`） |
| `app_entry.py` / `12306.spec` / `build_exe.bat` | PyInstaller 打包入口、配置和构建脚本 |
| `config.example.json` | 示例配置（乘车人“奶龙”，示例路线 北京 → 上海，筛选到北京南 / 上海虹桥） |
| `config.json` | 你的本地配置；不存在时自动读取示例，保存配置后生成（已加入 `.gitignore`） |
| `start.bat` | 源码方式命令行启动（调用 `12306_grab.py`） |
| `requirements.txt` | 源码运行依赖（Playwright；Pillow 可选；打包需要 PyInstaller） |
| `LICENSE` | MIT 开源许可证 |
| `ui_preview.png` 等 `ui_*.png` | 界面截图（演示数据已脱敏） |
| `browser_data/`、`cache/` | 浏览器登录态与车站缓存（自动生成，已忽略） |

## 时间怎么算（重要）

- 目前预售期为 **15 天（含当天）**：`开售日 = 乘车日 - 14 天`。
  例如乘车日 `2026-12-29`，则在 `2026-12-15` 开售（是否已开售以 12306 实际页面为准）。
- **不同车站起售时间不同**（8:00–18:00 之间）：打开 12306 App → 我的 → **起售时间**，输入车站和日期查询。
- 本脚本 `start_time` 填的就是“开售那天的起售时间”，精确到秒。
  开售当天提前 **10–15 分钟**启动脚本、扫码登录，然后等它自己到点开抢。

## 从源码运行（需要 Python）

只有不使用 exe、直接运行源码时才需要 Python 3.10+：

```powershell
pip install -r requirements.txt
playwright install chromium
```

需要自己打包 exe 时再执行 `pip install pyinstaller`。

Pillow 只用于界面里的半透明感叹号图标；未安装时会自动用 Canvas 绘制替代。

脚本会启动**有界面的浏览器**（默认优先本机 Chrome，其次 Edge，否则用 Playwright 自带 Chromium；正式抢票别用 `--headless`，扫码和滑块都需要界面）。

## 图形界面（推荐）

![界面截图](ui_preview.png)

城市搜索、同城车站筛选与日期选择（出发城市只能选城市；具体车站放在筛选里）：

![城市搜索下拉](ui_station_popup.png)

![同城车站筛选](ui_station_filter_popup.png)

![日期选择](ui_date_popup.png)

席别优先级（点选顺序即优先级，`✓` 后的数字越小越优先）：

![席别优先级](ui_seat_popup.png)

开抢与频率每个设置项的悬停介绍：

![开抢与频率提示](ui_frequency_tips.png)

双击 `12306TicketAssistant.exe`（打包版，推荐）或 `12306_ui.bat`（源码版），或源码方式运行：

```powershell
cd 12306_grabbing
python 12306_ui.py
```

第一次运行如果目录里没有 `config.json`，界面会自动读取示例配置 `config.example.json` 作为演示配置；点“保存配置”或开始任务后写入 `config.json`。打包版读取内置示例，写到 exe 同目录。

- 左侧表单：行程、车次与席别、乘车人与票种、学生优惠/残疾人座位提示默认回答、开抢时间与频率、高级选项（浏览器、登录态目录、dry_run、手动确认、无头）。保存时写回 `config.json`。
- **乘车日期**：点击字段弹出月历（可翻月/翻年），点日期即可，不用手动输入格式。
- **出发城市 / 到达城市**：只列出城市；**出发站筛选 / 到达站筛选**：只列出所选城市内的具体车站（可多选，已选项带 ✓）。两类字段点击后在正下方弹出可搜索下拉框（不是新窗口），输入中文或拼音会按吻合度显示前 12 个选项；支持 ↑↓ 选择、回车确认、Esc 关闭。
- **席别优先级**：点击字段在下方弹出席别列表，点选顺序就是优先级（`✓` 后的数字越小越靠前）；再点一次取消，可“清空已选”。
- **出发城市、到达城市、出发站筛选、到达站筛选**标签旁也都有灰色感叹号：悬停可看“城市范围”和“同城车站筛选”的区别；筛选框留空表示该城市所有车站都接受。
- **车次 / 车次前缀**标签旁的灰色感叹号：鼠标悬停显示说明（已移到标签与输入框之间）。
- **开抢与频率**里的每个设置项（开抢时间、持续分钟、查询间隔、随机抖动、登录等待、下单等待）标签旁也都有感叹号，悬停可查看该项的作用说明。
- 右侧：实时日志与状态；底部按钮：
  - **保存配置**：校验并写入 `config.json`。
  - **测试查询**：自动用无头浏览器查一次票，不登录、不下单，最长约 2 分钟。
  - **开始抢票**：启动后台抢票任务（打包版调用同一个 exe 的命令行模式，源码版调用 `12306_grab.py`；正式流程会打开浏览器，首次需扫码登录）。
  - **停止**：结束子进程及其浏览器（任务树一起结束）。
- 关闭界面时若任务仍在运行，会先询问是否停止并退出。
- 界面和命令行共用同一份 `config.json`。

## 配置 `config.json`

| 字段 | 说明 |
| --- | --- |
| `date` | 乘车日期，`YYYY-MM-DD` |
| `from_station` / `to_station` | 出发城市 / 到达城市，如 北京、上海（界面里只允许选择城市） |
| `departure_stations` | 可选；同城范围内的实际上车站筛选（界面里的“出发站筛选”），可多选，如 `["北京南", "北京西"]`；留空 = 该城市所有车站都接受 |
| `arrival_stations` | 可选；同城范围内的实际到达站筛选（界面里的“到达站筛选”），可多选，如 `["上海虹桥", "上海"]`；留空 = 该城市所有到达站都接受。同一车次有多个到站时会按它精确匹配区间 |
| `trains` | 指定车次列表，如 `["G1", "G3"]`，**按列表顺序优先**；留空则看 `train_prefixes` |
| `train_prefixes` | 只抢某些前缀的车，如 `["G", "D"]`；`trains` 非空时忽略此项；两者都空 = 不限车次 |
| `seat_types` | 席别及**优先级**，如 `["二等座", "一等座", "无座"]`；支持：商务座、特等座、优选一等座、一等座、二等座、高级软卧、软卧/一等卧、动卧、硬卧/二等卧、软座、硬座、无座、其他 |
| `passengers` | 要勾选的乘车人姓名（必须与 12306 常用联系人**完全一致**）；正式抢票必填。示例里填的是 **奶龙** |
| `ticket_type` | 票种，示例为 `成人票`；确认订单页会把所有已选乘车人的票种下拉框设成该值。选学生票需要乘车人已完成学生优惠资质核验且优惠区间覆盖行程；若 12306 因资质/区间/次数提示学生票失败，脚本会自动改用 `成人票` 重试 |
| `prompt_answers` | 页面/弹窗提示的默认回答，按键名匹配，示例为 `{"学生优惠": "否", "学生票优惠": "否", "残疾人": "是"}`；出现“是否使用学生优惠”就按配置点选，出现“是否分配残疾人座位”按配置点选。提交订单、等待结果及支付页停留期间都会持续检查并自动点选 |
| `start_time` | 开抢时间 `YYYY-MM-DD HH:MM:SS`（当天站点起售时间）；留空 = 立即开始查询 |
| `dry_run` | `true` = 只查询不下单（默认，先用来验证）；正式抢票改 `false` |
| `manual_confirm` | `true` = 脚本只负责查到票并点进确认订单页，乘车人/席别/提交由你手动做（页面改版时的兜底方案） |
| `max_duration_minutes` | 开始后持续查询多少分钟，默认 10（风控角度建议短时间集中抢，别整天挂机） |
| `interval_seconds` | 两次查询的基础间隔，默认 1.5 秒 |
| `interval_jitter_seconds` | 每次间隔的随机抖动范围（±秒），默认 0.5；降低固定节奏的机器特征 |
| `profile_dir` | 浏览器用户数据目录，保存登录态 |
| `headless` | 是否无头模式；正式抢票保持 `false` |
| `browser_channel` | `auto` = 优先用本机安装的 Chrome / Edge，否则用内置 Chromium；也可写 `chrome`、`msedge`、`chromium` |
| `login_timeout_seconds` | 等待扫码登录的超时秒数 |
| `order_timeout_seconds` | 提交订单后等待结果/验证的超时秒数 |
| `purpose_codes` | 默认 `ADULT`（成人票）；学生票等需要自行调整并核对确认页票种 |

> 12306 余票查询会按同城展开：出发地选“北京”会返回北京南、北京西、北京站等所有北京车站。因此配置里 `from_station` / `to_station` 填城市，`departure_stations` / `arrival_stations` 再把范围收窄到具体车站。示例配置：`2026-12-29`，北京 → 上海（出发站筛选 北京南、到达站筛选 上海虹桥），车次 G1 / G3，乘车人“奶龙”，成人票，`dry_run: true`。人名、站点和车次都可以按界面里的选择器替换成自己的行程；改完先点“测试查询”确认能正常查票，再把 `dry_run` 改成 `false`。

## 使用步骤

1. **改配置**：填好 `date`、出发/到达城市 `from_station` / `to_station`；需要限定具体车站时再填 `departure_stations` / `arrival_stations`，以及 `trains`（或 `train_prefixes`）、`seat_types`、`passengers`。
   先保持 `dry_run: true`。
2. **验证脚本**（不需要登录、不会下单）：

   ```powershell
   cd 12306_grabbing
   python 12306_grab.py --config config.json --once
   ```

   如果目录里还没有 `config.json`，命令行会自动改用同目录的 `config.example.json`。

   看到 `探测成功：当前有符合条件的目标余票` 就说明网络、车站名、查询都正常。
   注意：`--once`/`dry_run` 只对**已进入预售期**的日期有效；日期太远会提示“尚未进入 15 天预售期”。

3. **正式抢票**：把 `dry_run` 改成 `false`，把 `start_time` 设为开售日期 + 站点起售时间，然后：

   ```powershell
   python 12306_grab.py --config config.json
   ```

   或者双击 `start.bat`。脚本会弹出浏览器：
   - 用 **12306 App 扫码登录**（脚本会自动等待，登录态保存在 `browser_data/`）；
   - 到 `start_time` 自动开始，按约 1.5 秒（带随机抖动）查一次余票；
   - 有票 → 点“预订” → 确认订单页勾乘车人、选席别 → 提交订单、点确认；
   - 出现**滑块/安全验证**时脚本会响一声并提示，切到浏览器里手动拖好即可，脚本会继续等待；
   - 进入支付页后，按页面提示时限（通常 30 分钟）在浏览器里付款，付款后回终端按回车关闭。

4. **没抢到**：脚本会在 `max_duration_minutes` 内持续重试；结束后去 12306 App 提交候补（多勾几个车次、日期、席别，接受新增列车，成功率更高）。

## 常见问题

- **提示“尚未进入 15 天预售期”**：还没到开售日。开售当天再启动，或把 `start_time` 设成开售时间后让它等待（不建议提前几天挂机）。
- **确认订单页找不到乘车人**：`passengers` 姓名和 12306 常用联系人不一致；先看脚本打印的“页面乘车人”列表再改。
- **确认页没有目标席别 / 页面结构变了**：把 `manual_confirm` 设为 `true`，脚本只做到点进确认订单页，剩下手动完成；或者根据日志调整 `grab_core.py` 里的选择器。
- **查询失败/要求验证**：可能查询太快或登录态失效。脚本会自动退避重试；登录态失效会提示重新扫码。
- **学生票/儿童票**：票种由 `ticket_type` 决定（示例为成人票）；选学生票前确认乘车人已完成学生优惠资质核验且优惠区间覆盖行程，并核对确认页的票种是否正确。
- **没有票了**：候补是官方队列表，脚本不会绕过它；脚本抢的是开售瞬间以及后续动态放出的余票。

## 会不会被风控 / 封号

12306 在 2026 年多次通报：用大数据风控识别“频繁大量为非本人购票的注册账号”“频繁大量为非本人订单支付的支付账户”“伪造终端设备、模仿用户购票操作”等行为；处置手段包括加强登录认证、放入慢速队列、拦截异常支付账户出票等。官方没有公开判定阈值，任何脚本都给不出“绝对不被标记”的保证。

本脚本降低命中画像的地方：

- 复用真实浏览器和真实登录会话：页面内 `fetch` 与官网共享同一 TLS / HTTP 指纹与 cookie，点“预订”走官网自己生成的加密参数，没有自造协议或模拟加密参数。
- 默认自动使用本机 Chrome / Edge（`browser_channel: auto`），UA 由浏览器自身生成，UA 与 UA-CH 的版本、品牌保持一致。
- 查询间隔带随机抖动；默认只跑 10 分钟；单账号、本人乘车人、本人支付。

仍然会被专业风控看出的地方：

- 仍是 Playwright / CDP 驱动的浏览器，自动化环境痕迹存在；滑块验证码和登录验证需要你手动完成。
- 确认订单页的“勾选乘车人 / 选择席别”由页面 JS 触发（事件 `isTrusted=false`），查询接口也由页面 JS 发起。
- 开售时刻的周期性高频查询，与普通用户的手动操作有差异。
- 长时间挂机、多账号、多开浏览器、挂代理、频繁为大量非亲友购票，会很快放大风控命中率。

降低概率的实用做法：只在开售前后几分钟内运行（`start_time` 设为起售时间，`max_duration_minutes` 设 5–15）；单账号单浏览器；不共享账号、不叠加第三方“加速包”/代抢；本人及亲友订单、本人支付；出现验证码就手动完成；开售后没抢到就去官方候补，而不是继续长时间高频刷新。

## 其它现成开源项目（备选）

这些项目都可以参考或直接用，但 12306 页面/接口变动频繁，使用前先看仓库最近更新时间：

- [pjialin/py12306](https://github.com/pjialin/py12306)：老牌 Python 抢票项目，支持多任务/多账号/通知，基于接口查询。
- [F18-Maverick/EasyTicket](https://github.com/F18-Maverick/EasyTicket)：`pip install EasyTicket`，基于 Selenium 的抢票工具。
- [jfyGiveMeFive/ticketGrabbing](https://github.com/jfyGiveMeFive/ticketGrabbing)：Python 3 现代化的 Selenium 刷票脚本。
- [kexin94yyds/High-speed-rail-ticket-grabbing](https://github.com/kexin94yyds/High-speed-rail-ticket-grabbing)：Python + Selenium，含自动登录、查询、选座、下单。
- [testerSunshine/12306](https://github.com/testerSunshine/12306)：早期知名 12306 项目，是否仍可用需自行确认。
- GreasyFork 上搜“12306”可找到 Tampermonkey 抢票/助手脚本。

本脚本与上面项目相比的区别：直接复用 12306 网页的登录会话与查询流程，结构更简单，重点做了**开售前等待 + 页面内高频查询 + 下单页自动勾选**这条最短路径，并且能随时改为 `manual_confirm` 手动确认。

## 打包 Windows 可执行文件

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --clean 12306.spec
```

也可以双击 `build_exe.bat`。产物在 `dist\12306TicketAssistant.exe`。`12306.spec` 已配置：

- 单文件打包，内置 Python 与 Playwright 驱动（exe 约 70 MB；浏览器仍使用系统 Chrome / Edge）；
- 内嵌 `config.example.json`；本地存在 `cache/station_name.js` 时也一并打包；
- 管理员清单：启动时请求管理员权限；
- 同一个 exe 两种模式：无参数启动界面，带 `--config ...` 参数运行时执行后台查票/下单任务。

需要打无管理员权限的测试版时：

```powershell
$env:BUILD_ADMIN='0'; $env:BUILD_NAME='12306TicketAssistant_test'
python -m PyInstaller --noconfirm --clean 12306.spec --distpath dist_test --workpath build_test
```

## 隐私

- `config.json`（乘车人姓名、行程等）和 `browser_data/`（登录态 cookie）已在 `.gitignore` 中忽略，提交前可以再 `git status` 确认一次。
- 仓库里的示例配置、截图与 README 使用演示乘车人“奶龙”和示例站点，不含真实个人信息。

## 许可证

MIT License，详见 [LICENSE](LICENSE)。

## 来源

- 预售期 15 天（含当天）及购票日历：[光明网转载中国铁路](https://m.gmw.cn/2026-01/19/content_1304309432.htm)
- 铁路 12306 官方候补规则与“候补成功率 70% 以上”：[北京市政府网站转载中国铁路](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202604/t20260430_4629701.html)
- 车站起售时间查询入口（12306 App → 我的 → 起售时间）：[南京广播电视台](https://m.gmw.cn/2026-01/19/content_1304309864.htm)
- 12306 对异常账号 / 支付账户的风控处置（2026-04 通报）：[光明网](https://m.gmw.cn/2026-04/19/content_1304424492.htm)
- 12306 识别“伪造终端设备、模仿用户购票操作”等异常行为（2026-10 报道）：[中国网](http://railway.china.com.cn/2026-10/15/content_118734231.shtml)
