# MAS Memory Cards · 多智能体长期记忆卡库

在 ALFWorld 的 134 道任务上，如果保留团队已有的历史示范和纠错提示，只在 Manager 第一次决策前额外提供一段经验，哪些任务会从中受益？

本仓库基于 [ljs958/ljs11111](https://github.com/ljs958/ljs11111) 的 `current` 方法，提供记忆卡抽取、固定历史对照、五组评测脚本和 670 条脱敏逐题结果。上游负责模型调用、多智能体协作、环境交互和评分。本项目研究额外发送记忆的边际效果。

## 实验结果

![表 1　多智能体长期记忆方法在三个数据集上的表现](table.png)

表 1 前四行是上游项目的本机复现结果[上游主表](https://github.com/ljs958/ljs11111/blob/453b80328c54e3ccae5d3f3795c7a4abaf02c187/docs/记忆个性化分配.md#23-已有证据与对照基线)，成本包含记忆写入。下表列出本次 ALFWorld 固定历史实验的逐组对照，成本按每题执行 tokens 计算。

| 方法 | 通过数 | 通过率 | 每题执行 tokens ↓ | 转对 | 转错 | 配对 p 值 |
|---|---:|---:|---:|---:|---:|---:|
| Current | 115/134 | 85.82% | 70,121 | — | — | — |
| + Flow 流程卡 | 118/134 | 88.06% | 66,147 | 7 | 4 | 0.549 |
| + Step 步骤卡 | **119/134** | **88.81%** | **65,577** | 8 | 4 | 0.388 |
| + Repair 纠错卡 | **119/134** | **88.81%** | 65,968 | 6 | **2** | 0.289 |
| + Joint 三类联合 | 118/134 | 88.06% | 65,932 | 7 | 4 | 0.549 |

每题成本为整组执行输入和输出 tokens 之和除以 134，含实际注入文本。各组复用同一历史归档，写入模型开销仅在上游生成历史时发生。转对和转错均相对同题的 Current。p 值来自双侧精确 McNemar 检验，未校正多重比较。

- **步骤卡**挽回 8 题，同时有 4 题由对转错。净增 4 题，每题成本下降 6.48%。
- **纠错卡**同样通过 119 题。它与步骤卡各有 4 道对方没做对的题。联合发送比单发步骤卡多做对 3 题、少做对 4 题。
- 五组成功任务的并集为 **125/134（93.28%）**，比最佳单组多 6 题。这是观察答案后逐题选组的上限。实际分配器需要提前预测哪些题值得加卡。
- 本轮只跑了一个种子。四个配对检验的 p 值均大于 0.05。

## 复核结果 · 无需 GPU

Python 3.11 或以上，以下命令只依赖标准库。

```bash
git clone https://github.com/mesci-cmd/mas-memory-cards.git
cd mas-memory-cards
python analyze.py
python -m unittest -v
```

[results.csv](results.csv) 每行对应一个题号和实验组，记录是否通过、执行 tokens、环境步数、模型调用数和额外投递卡数。分析脚本会核查题号覆盖、重复记录和取值，并计算配对差异。原始请求、环境轨迹、模型权重及账号配置保留在本地。

## 卡库怎么生成

```mermaid
flowchart LR
    A[Current 历史公开轨迹] --> B[有效且整题成功]
    B --> C[过滤拒绝与缺失记录]
    C --> D[按序聚合 --> 流程卡]
    C --> E[动作与反馈 --> 步骤卡]
    B --> F[失败、补救、重试 --> 纠错卡]
    D --> G[按题冻结历史与候选池]
    E --> G
    F --> G
    G --> H[首次 Manager 调用]
```

原始 Current 归档中 115 题通过。上游的 `traces.project` 将工具调用和公开反馈整理为 `episode.json` 中的决策序列。卡库基于规则抽取，无额外 LLM 调用。每张卡均带来源任务、事件序号、证据哈希及内容 ID。

| 卡片 | 数量 | 抽取规则 |
|---|---:|---|
| Flow | 115 | 对至少有两步合格动作的任务，按顺序保留目标和动作文本。 |
| Step | 1,036 | 每个合格动作一张，保留子目标、前态、操作、动作和直接反馈。过滤终止、拒绝、关键字段截断等记录。整题成功仍可能包含绕路。 |
| Repair | 6 | 同一子目标下连续三次交互，首次失败、补救得到确认、原动作重试成功。保留三段原文。 |

例如，把冷却后的番茄放入微波炉时，第一次放入得到 `Nothing happens.`，打开微波炉再放入后得到确认。流程卡保留成功路径上的动作，步骤卡保留打开微波炉时的观察，纠错卡同时保留失败和随后两次交互。

**纠错卡的适用范围。** 原实验先查看归档，人工指定第 3、44、45、86、128、132 题的事件位置，再由程序核验。公开版默认扫描所有相邻三元组。核验规则仍依赖 ALFWorld 的英文反馈及 go to、open 等动作，无法覆盖多步补救与修改参数后重试。规则设计参考过这批评测轨迹，存在测试集适配风险。

## 如何控制变量

1. 从原始 Current 运行的提交顺序恢复历史。第 n 题只访问原运行前 n−1 题，先冻结候选，再纳入本题。每题对照原始 plan 的审计信息。
2. 用当前题目做 BM25 检索，按类型各取最多 4 张。五组共用每题的历史快照、候选池和加卡前输入。各分支产生的新轨迹不回写到下一题。
3. `none` 保留 Current 原有示范和纠错提示。三个单卡组在首次 Manager 调用时选择对应类型中首张能放入上下文的卡，后续调用沿用 Current。Flow、Step、Repair 实际投递题数分别为 132、132、131。
4. `joint` 按 Flow、Step、Repair 的顺序拼接单卡组实际投递的卡，并整体检查上下文。前两题无额外卡，第 3 题有两张，之后 131 题各发三张。若整组超限则全部省略。
5. 五组采用 Qwen3.5-9B，关闭思考，seed 42，温度 0.2，top_p 1。上下文 32,768，每次生成最多 1,024 tokens，整题至多 80 次调用和 30 个环境步骤。各组共用这些上限，实际总 tokens 随轨迹而变化。

## 在上游项目中重跑

在 Linux 上使用 Python 3.11。以下假设两个仓库位于同一父目录。按[上游运行指南](https://github.com/ljs958/ljs11111/blob/453b80328c54e3ccae5d3f3795c7a4abaf02c187/docs/运行与验证.md)安装依赖、FGWAlign、CoEvolve、ALFWorld 0.4.2 和 TextWorld 1.7.0，准备游戏数据和兼容 OpenAI 的 Qwen/Qwen3.5-9B 服务。脚本连接你指定的模型服务。请使用有权限的空闲资源。

```bash
# 从本仓库根目录开始
export CARDS="$PWD"
git clone https://github.com/ljs958/ljs11111.git ../ljs11111
export UPSTREAM="$(cd ../ljs11111 && pwd)"
cd "$UPSTREAM"
git checkout 453b80328c54e3ccae5d3f3795c7a4abaf02c187
# 在此按上游指南安装环境并激活虚拟环境
export PYTHONPATH="$UPSTREAM/external/CoEvolve:${PYTHONPATH:-}"
export ALFWORLD_DATA=/path/to/alfworld
export TEAM_TOKENIZER=/path/to/Qwen3.5-9B
export TEAM_BASE_URL=http://127.0.0.1:8000/v1
export CURRENT_RUN="$UPSTREAM/runs/alf-current"
export CARD_RUN="$UPSTREAM/runs/alf-cards"

python -m team_memory.benchmark alfworld --check
# 已有同版本完整的 134 题 current 归档可直接复用
python -m team_memory.benchmark alfworld --method current \
  --base-url "$TEAM_BASE_URL" --tokenizer "$TEAM_TOKENIZER" --output "$CURRENT_RUN"

cd "$CARDS"
export REPAIR_MODE=auto
bash run.sh freeze
bash run.sh none
bash run.sh flow
bash run.sh step
bash run.sh repair
bash run.sh joint
bash run.sh analyze
```

如需鉴权，在本地设置 `TEAM_API_KEY`。保留普通 Python 断言检查。每次新实验用独立的 `CARD_RUN`。冻结只运行一次，三个单卡组都完成后再运行联合组。已提交记录可续跑，遇到未提交的题目目录先检查日志并备份移走该目录。运行数据放在仓库外。

| 文件 | 用途 |
|---|---|
| [bank.py](bank.py) | 步骤卡、流程卡、BM25、证据标识与渲染 |
| [fixed134.py](fixed134.py) | ALFWorld 纠错核验、冻结历史、对照与三个单卡组 |
| [joint134.py](joint134.py) | 读取三组已发送的卡片 ID，联合投递 |
| [analyze.py](analyze.py) | 从公开 CSV 或本地五组提交重算指标 |

**复现范围。** 原始实验用人工核验位置，`REPAIR_MODE=reviewed` 仅适用于原始事件顺序一致的归档。新生成轨迹建议使用默认的 `auto`。在原始归档上验证过自动扫描，生成的卡片目录与 134 份冻结候选文件均与原实验逐字节一致。重新运行上游可能得到不同的历史动作、卡片数量和分数。公开 CSV 可以复核表中数值，重新推理则需要自行生成历史。

## 下一步

1. **验证分配价值。** 针对单卡组互有得失的任务，在相同决策点对照发送与留空，记录接收者已有信息、转对、转错和增量成本。
2. **分离角色与时机。** 固定卡片，分别测试 Manager 规划前、Executor 执行前和错误反馈后投递。用独立任务选择规则。
3. **检验长期收益。** 固定规则后更换种子与题序，让各组从空库独立积累，在独立任务上报告通过率及含写入的总成本。
