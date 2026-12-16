Feature: F-99n 检出对象本地命中——alternates 直写/协商 refs 预置/检出统计块
  背景：F-99k 真机实证 repo init --reference 在本落位布局下不落盘 project-objects
  alternates，检出对象仍走网络（每仓 ~29MB）。本组场景钉住：checkout.sh 在
  repo init 后按清单逐仓直写 alternates（真身路径，已存在追加不覆盖，排除
  manifests/repo 自身，镜像缺仓跳过）；sync 后预置协商 refs/mirror-seed/head；
  完成后输出【检出统计】（逐仓 [本地对象]/[网络回退]、仓数、.repo 体积、耗时、
  自查命令）；附录裸命令以本地镜像 file:// 为主、github 真仓为回退；无删除路径。

  @SC-F99N-01
  Scenario: SC-F99N-01 checkout.sh 模板含 alternates 直写/refs 预置/统计块标记
    When 检查 checkout.sh 模板 F-99n 标记
    Then alternates 直写块与 PY99N 解析器与统计块标记齐全

  @SC-F99N-02
  Scenario: SC-F99N-02 附录裸命令 file:// 为主且保留 github 回退
    When 检查安装器附录裸命令
    Then 附录以 file:// 为主且 pinned github 回退串保留

  @SC-F99N-03
  Scenario: SC-F99N-03 stub 检出后 alternates 落盘且统计块标注本地命中
    Given 构造镜像落位夹具（双源清单：1 仓有镜像 1 仓缺失）与 stub repo
    When 运行生成的 checkout.sh
    Then alternates 指向 mirror 真身且缺镜像仓跳过且协商 refs 已预置

  @SC-F99N-04
  Scenario: SC-F99N-04 检出统计块输出本地对象/网络回退与体积耗时
    Given 构造镜像落位夹具（双源清单：1 仓有镜像 1 仓缺失）与 stub repo
    When 运行生成的 checkout.sh
    Then 统计块含仓数与本地命中回退分布与自查命令

  @SC-F99N-05
  Scenario: SC-F99N-05 checkout.sh 无删除路径（只新增不删除落位/检出对象）
    When 检查 checkout.sh 删除路径
    Then 无 rm -rf/unlink 指向 .repo/project-objects 或 .repo/projects 或 mirror 落位

  @SC-F99N-06
  Scenario: SC-F99N-06 alternates 相对路径化（检出后无绝对前缀且解析目标存在）
    Given 构造镜像落位夹具（双源清单：1 仓有镜像 1 仓缺失）与 stub repo
    When 运行生成的 checkout.sh
    Then alternates 指向 mirror 真身且缺镜像仓跳过且协商 refs 已预置

  @SC-F99N-07
  Scenario: SC-F99N-07 mirror 与工作区整体搬迁后相对 alternates 仍解析到真身
    Given 构造镜像落位夹具（双源清单：1 仓有镜像 1 仓缺失）与 stub repo
    When 运行生成的 checkout.sh
    And 整体搬迁 mirror 与工作区到新路径
    Then 搬迁后相对 alternates 仍解析到镜像真身
