# Integrated Factory

**集成工厂**是一个 Mindustry Java Mod 工程，目标是把多条生产线集成到紧凑的工厂结构中。

当前状态：已有七个方块（1×1 集成外壳、2×2 集成外壳、2×2 工厂核心、物品与流体输入/输出口），实现了结构判定、电网合并、物品与液体路由、输出口过滤与核心液体 bar。合法外框尺寸为 6×6 至 16×16（含两格外壳）。核心使用四向朝向：只有完整位于结构环边框内且箭头侧紧邻两格都指向内区的核心才管理该空间；相邻合法矩形可以共用边框带与边框上的核心，同一空间有多个朝内核心时它们全部不能成型。已成型的集成工厂不能嵌套另一座已成型的集成工厂：内层完整外矩形全部位于外层内区时只让外层报 `NESTED_FACTORY`，内层保持成型；拆除、旋转或使内层失效后，外层在下一次正常重检中恢复。不相邻或仅相邻、共边、共用边框带或共用端口的工厂仍可同时成型。核心可在原地旋转并立即重检，方向显示沿用原版可旋转方块的贴图旋转与方向箭头。七个方块已接入 S 星与 E 星的战役科技树：工厂核心位于各星球的初始核心之下，其余六个方块位于各自星球的工厂核心之下；研究价格使用默认公式，E 星沿用科技树默认研究倍率。已成型但电网没有供电时，工厂核心不会向内部工厂供应物品或液体，也不会收集它们的产物；恢复供电后继续运行。行为细节见 [docs/development-retro.md](docs/development-retro.md) 与 `REPO-CONTEXT.md`。

## 环境要求

- JDK 17
- 首次构建需要能访问 Mindustry 的 `dependencies.jar`；离线时可用本地 JAR 覆盖
- Android 发行版构建需要 Android SDK：设置 `ANDROID_HOME` 或 `ANDROID_SDK_ROOT`，并安装任一 Android Platform 与带 `lib/d8.jar` 的 Build-Tools

## 构建

```powershell
.\gradlew.bat jar
```

产物在 `build/libs/IntegratedFactoryDesktop.jar`。这个版本保留视觉探针，供 `python verification/run.py visual` 使用，不用于发布。

发行版（桌面端与 Android 通用，不包含 `integratedfactory.clientprobe`、`integratedfactory.verification` 等测试代码）：

```powershell
.\gradlew.bat clean deploy
```

产物在 `build/libs/IntegratedFactory.jar`，内含生产类、Android `classes.dex`、`mod.hjson` 与全部资源。D8 的 classpath 会从 SDK 的 Build-Tools 读取，不依赖 PATH 中的 `d8`。

本机 `.mindustry-init/config.properties` 已指向资源池时，构建默认读取其中与 `mindustryVersion` 匹配的 `dependencies.jar`；也可以用 `-PmindustryDependency` 显式覆盖：

```powershell
.\gradlew.bat jar -PmindustryDependency="C:\path\to\dependencies.jar"
```

## 工程结构

```text
src/integratedfactory/
├─ IntegratedFactory.java     # Mod 入口
└─ content/
   └─ Blocks.java             # 所有方块实例与注册入口
```

方块实现类放在 `world/` 下，目录按上游 `mindustry.world.blocks` 的分类组织。用户可见文案统一走 bundle，并保持中英文同步。

## 版本

- Mindustry：`v160.8`
- `minGameVersion`：`160`

## 开发经验

流程、任务拆分、验证方式与踩坑清单见 [docs/development-retro.md](docs/development-retro.md)。验收命令是 `python verification/run.py all`。
