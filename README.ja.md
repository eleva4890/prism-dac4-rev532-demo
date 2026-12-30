# PRISM 汎用チップ経路の合成4ビットDAC

[English](README.md)

HG1前に、1件のWorkでR–2R DACの検証器を試す例です。設計の承認や製造提出の許可は含みません。製品候補のレイアウト、抽出後の原本、測定波形も含みません。

## 確認範囲

[公開回路](https://github.com/eleva4890/prism-ic/blob/cb3fc09760fa1dd8d1f999eec2a9bd23ea96f0ad/packages/prism-cli/adapters/undine/fixtures/dac/dac4.spice)の条件はSKY130A、TT、1.8 V、27 ℃です。[契約](governance/contract.json)で電気特性の5項目を定義しています。他のPVT条件、歩留まり、製造可否はこの試験からは判断できません。

- `verify/reference/nominal.sch` は公開SPICEの29素子を配置し直した検証用の回路図です。8素子の `pin_control.sch` では、入力端子を入れ替えた誤接続を識別できるか確認します。
- `I_top` の正負対照には、抵抗1個だけのGDSをそれぞれ収録しています。設計どおりの抵抗と長さを変えた抵抗の識別を試します。
- 最終候補のDRC、LVS、PEX後の電気特性は実装後に個別に確認します。正常対照の合格から最終候補の合格は推定できません。

## 実行方法

[PRISMの導入手順](https://github.com/eleva4890/prism-ic/blob/d84eb9a9d03e5a85004f4fa8fc76ea84ea299a7c/BOOTSTRAP.md)に従い、信頼するEngineとこのリポジトリの呼び出し先に一致するCIを使います。隔離環境に[必要なEDAとPDK](governance/toolchain.json)を用意します。変更のない作業コピーで `prism sync --check --root .` と `prism hg1-precheck --root . --json` を実行して準備状況を確認し、`prism ralplan-evidence --root . --check-mode full --no-cache --json` で機械検査を実行します。証拠の保存先は作業コピーの外に置きます。

`prism.json` のモデル名は設定例です。認証情報、配布署名者の設定、試行台帳、検証器の配布ブランチは含みません。正式運用には案件固有の配布設定、独立審議、人間による承認が必要です。GitHubの標準Runnerには固定EDA環境がありません。環境不足による停止から回路の合否は判断できません。
