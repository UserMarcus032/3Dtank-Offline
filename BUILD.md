# ARM Alpha 20 构建说明

使用 Astral python-build-standalone 20261211 的 cpython-3.13.18+20261211-aarch64-unknown-linux-musl-noopt+static-full.tar.zst，压缩包 SHA256 为 49da3cea1e25472c037026a40166d589803d482f34c5004f1b1534883c494a06。保留 python/install 和 python/licenses 目录结构。

本仓库提供本地服务源码、初始数据、客户端适配和打包脚本。原客户端 Unity 工程、基础 APK、外部依赖和签名私钥均未纳入源码。仅凭本仓库不能从零编译原客户端。游戏素材及第三方组件权利归各自权利人。请使用有权使用的本地文件。

## 运行与验证

下载 Release 中的 APK 放在仓库根目录，用 Windows Python 3.13 运行以下命令。测试会在临时目录展开服务并通过回环连接检查初始车库、登录和存档。不要使用 -O 参数。

    python -B verify.py

boot.py 由 LocalBoot.cs 启动。localgame.py 处理车库、战斗及存档，map_runtime.py 和 practice_world.py 负责地图和环境。depot.json 为干净初始数据。pack.py 使用明确的文件清单，新增地图时需同步更新。

## 自行打包

使用独立 Windows 构建目录，以下相对路径从仓库根目录开始。

1. 准备相同版本的基础客户端 base.apk，SHA256 为 9993B7B83CD60D554892ECE58C25D341DC7B90C3F5F35FE59F9C421B82F90C82。从其中 assets/bin/Data/Managed/ 解出 DLL 至根目录。发布版已修改，不能直接当作基础包。
2. 准备 Mono.Cecil.dll 0.11.5、Google apksig.jar 8.7.3、JDK 和 .NET Framework 4 的 csc.exe。按需修改 sign.ps1 的 JDK 路径。
3. 在 python/install 下放置静态 ARM64 Linux musl CPython 3.13 的 bin/python3.13 和 lib/python3.13，将许可文本置于 python/licenses/*.txt。测试用解释器 SHA256 为 827FDA778E9BCE2065B9DBA1EE83B427A3D12B90C570E814400E41E47B6CE512。
4. 用 keytool 生成自己的 PKCS12 文件 alpha.p12，别名 alpha。将同一密码仅通过当前进程环境变量 BUILD_PASS 提供。勿提交密钥、密码或运行时存档。自签包无法覆盖其他签名的同包名安装。
5. 在 PowerShell 中逐行执行，遇到错误立即停止。更新内置服务时同时更新 LocalBoot.cs 的 build-arm-alpha20 标记。

        csc.exe /nostdlib /noconfig /target:library /r:mscorlib.dll,System.dll,UnityEngine.dll,ICSharpCode.SharpZipLib.dll,Assembly-CSharp.dll,precompileArenaRoom.dll,protobuf-net.dll LocalBoot.cs
        csc.exe /r:Mono.Cecil.dll Patch.cs
        ./Patch.exe
        python -B prepare.py
        python -B pack.py
        ./sign.ps1
        csc.exe /r:Mono.Cecil.dll,ICSharpCode.SharpZipLib.dll Verify.cs
        ./Verify.exe Offline-Alpha20-ARM.apk
        python -B verify.py

SHA256SUMS.txt 仅对应发布的测试包。自行构建的签名和文件时间会改变校验值。












