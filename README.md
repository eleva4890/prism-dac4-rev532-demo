# Synthetic 4-bit DAC for PRISM

[日本語](README.ja.md)

This public example exercises the generic `chip` path before HG1. It contains a one-Work R–2R DAC, its testbench and calibration inputs. It carries no approval or manufacturing authorization. There is no product layout, extracted product netlist or measured waveform in this repository.

## What the tests cover

The [published nominal circuit](https://github.com/eleva4890/prism-ic/blob/cb3fc09760fa1dd8d1f999eec2a9bd23ea96f0ad/packages/prism-cli/adapters/undine/fixtures/dac/dac4.spice) uses SKY130A at TT, 1.8 V and 27 °C. [The contract](governance/contract.json) defines the five electrical limits. Passing this exercise says nothing about statistical yield, other PVT points or suitability for silicon.

- `verify/reference/nominal.sch` is an independent drawing of the 29 devices in the public SPICE deck. The eight-device `pin_control.sch` exercises detection of swapped inputs. Both files are test inputs.
- The GDS data in the two `I_top` fixtures describes one resistor per file. The good control and deliberate length error test the verifier's ability to distinguish the two cases.
- The eventual candidate must separately demonstrate DRC, LVS and post-extraction performance. A schematic used for calibration cannot satisfy those obligations.

## Running the example

Start with the [PRISM installation guide](https://github.com/eleva4890/prism-ic/blob/d84eb9a9d03e5a85004f4fa8fc76ea84ea299a7c/BOOTSTRAP.md). Use a trusted engine and the same CI revision as the caller in this repository. Prepare the [declared tools and PDK](governance/toolchain.json) in an isolated environment. From a clean local checkout run `prism sync --check --root .` and `prism hg1-precheck --root . --json` for diagnostics. Run `prism ralplan-evidence --root . --check-mode full --no-cache --json` for the local mechanical checks. Store evidence outside this checkout.

Provider names in `prism.json` are examples. No credentials, distribution signer settings, trial ledger or verification branch are supplied. A real project needs its own distribution settings, independent review and human authorization. A standard GitHub-hosted runner lacks the fixed EDA installation. A stopped check does not establish any chip result.
