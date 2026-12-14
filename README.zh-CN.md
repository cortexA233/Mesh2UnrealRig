# Mesh2UnrealRig

[English](README.md) · **简体中文** · [下载 UE 5.8 插件](https://github.com/cortexA233/Mesh2UnrealRig/raw/refs/heads/main/dist/MeshToRig-2.0-UE5.8.zip) · [中文手册](MeshToRig/README.zh-CN.md)

在虚幻编辑器内，将静态网格生成可编辑的 **Skeleton、Skeletal Mesh 和 Control Rig**。你可以先调整关节、检查蒙皮权重，再到 Sequencer 里制作动画。拟合与蒙皮均在本机完成。

[![Iron 机器人与低多边形狐狸在虚幻编辑器中从静态网格、引导关节和权重热力图过渡到动画回放。点击打开英文实机演示。](media/preview.gif)](https://raw.githubusercontent.com/cortexA233/Mesh2UnrealRig/main/media/Iron-and-Fox.mp4)

**[观看或下载英文实机演示](https://raw.githubusercontent.com/cortexA233/Mesh2UnrealRig/main/media/Iron-and-Fox.mp4)** · 2 分 33 秒 · 1080p · [简体中文字幕](media/Iron-and-Fox.zh-CN.srt) · [英文字幕](media/Iron-and-Fox.en.srt)

## 在空白工程里试一次

1. 关闭 UE，将 [2.0 安装包](https://github.com/cortexA233/Mesh2UnrealRig/raw/refs/heads/main/dist/MeshToRig-2.0-UE5.8.zip) 解压到工程的 `Plugins` 目录。克隆仓库后只需复制其中的 `MeshToRig` 文件夹。检查路径是否为 `你的工程/Plugins/MeshToRig/MeshToRig.uplugin`。
2. 在「编辑 → 插件」中启用 **Mesh to Rig** 并重启。入口在顶部工具栏和「工具 → Mesh to Rig」中。插件在启动时读取编辑器语言。
3. 点击「Mesh to Rig → 生成示例静态模型」。在 `/Game/MeshToRigSamples` 下选中 `SM_Hound`，选择 **Quadruped、+X、Rigid**，勾选「先在视口调整关节」。
4. 选中关节球后按 **W** 移动，用「显示 / 隐藏权重」查看网格受该关节影响的范围。确认后点 **Build from Guides**。放弃预览或切换关卡前，点 **Clear Guides**。
5. 将生成的 `SK_Hound` 加入关卡序列，使用默认绑定 `CR_Hound`，移动一只脚的目标控制器并设置关键帧。重复生成时插件会新建带编号的目录，方便对照。

插件能直接生成四个示例模型，无需下载其他素材。视频里的 Iron 和狐狸原始模型不随仓库分发。

## 跟着视频操作

| 时间 | 操作 | 本次录制设置 |
| --- | --- | --- |
| 00:13 | 将 Iron 的 FBX 合并导入为单个静态网格 | Biped · +Y · Auto |
| 00:28 | 对照肩、肘、膝盖位置，查看权重 | 引导预览、关节轴和 IK 极向 |
| 00:50 | 生成 Iron 的绑定并打开节点图 | 19 个引导关节，含根骨共 20 根骨骼 |
| 01:04 | 给挥手和下蹲动作设置关键帧 | 双手、双脚各有一个 IK 目标 |
| 01:23 | 导入狐狸的静态 GLB 副本 | Quadruped · +Y · Smooth |
| 01:40 | 检查四肢和四节尾巴 | 对比前后腿权重 |
| 02:00 | 生成狐狸绑定，测试抬爪 | 21 个引导关节，含根骨共 22 根骨骼，四条腿分别使用 IK |
| 02:24 | 在同一个序列中回放两个角色 | 各自使用独立的 Control Rig 轨道 |

朝向请按**导入后模型的本地坐标**选择。视频中的两个模型都朝 +Y，插件自带的 Hound 朝 +X。站立角色要保持 Z 轴向上。若原 GLB 已有绑定，先在副本中移除旧蒙皮和动画，再导入静态网格。

视频录自 UE 5.8.3 编辑器，使用 Unreal Python 驱动操作。镜头运动、测试关键帧、英文旁白、画面标注和剪辑均为演示制作。插件负责生成绑定，挥手、下蹲和抬爪均由另设的关键帧驱动。[录制说明、模型署名和实测数据](docs/walkthrough.md)

## 功能范围

| 任务 | 可用工具 |
| --- | --- |
| 拟合模型 | 双足、四足、六足、蜘蛛、载具、骨链、自定义七类模板，以及「自动识别并预览」 |
| 调整蒙皮 | 编辑骨骼分支、指定部件归属、查看权重、锁定顶点、镜像与扭转辅助骨 |
| 制作动画 | 原生 FK、两段 IK、多段 FABRIK、脚掌滚动、空间切换与 IK/FK 姿势匹配 |
| 检查动作 | 检查绑定、逐帧扫描 Sequencer、跳转到问题帧 |
| 迭代资产 | 批量生成、重建副本、生成多级 LOD、IK Rig 与动画重定向 |

## 环境与限制

已在 Windows 和 UE 5.8.3 上实测。拟合需要可编辑的 LOD 0 几何。模型比例特殊或初始姿势不标准时，请先检查引导关节。几何诊断基于采样姿势的线性蒙皮估算，布料、道具及实际落脚情况仍需回放检查。请保留原始静态网格与默认绑定，以便检查和重建。

## 使用 Python 和运行测试

将静态狐狸导入下例路径后，在 UE 编辑器 Python 环境中运行以下代码。

```python
import unreal
import mesh_to_rig as mtr

source = unreal.load_asset("/Game/Inputs/Fox/SM_Fox")
guides = mtr.fit(source, profile="Quadruped", facing="+Y")
mesh, rig = mtr.generate(source, guides=guides, skin="Smooth")
report = mtr.audit_deformation(mesh, rig, guides)
print(report["status"], report["warnings"])
```

在独立的 UE 测试工程中通过 **Execute Python Script** 运行 [Tests/acceptance.py](MeshToRig/Tests/acceptance.py)。脚本会创建资产和引导配置，成功时输出日志包含 `MTRTEST ACCEPTANCE PASS`。要自行构建安装包，可在仓库根目录用 Python 3.10 或以上版本执行 `python tools/package.py`。

[中文手册](MeshToRig/README.zh-CN.md) · [实测数据](docs/walkthrough-checks.json) · [安装包 SHA-256](dist/MeshToRig-2.0-UE5.8.sha256)
