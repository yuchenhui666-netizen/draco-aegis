# Upstream references / 上游出处

This candidate contains standalone Python standard-library code and project documentation. It distributes no upstream Harness code, prompts, runtime packages, third-party Python distributions, or model-evaluation inputs and responses. No upstream endorsement is claimed.

| Reference | Use in this candidate | Upstream license |
|---|---|---|
| OpenAI Codex, commit `ec70888b9cf26069e10d4dc245b9425f17212b35` | Design reference for version preconditions and diff tracking | Apache-2.0. [Source](https://github.com/openai/codex/blob/ec70888b9cf26069e10d4dc245b9425f17212b35/codex-rs/app-server/src/config_manager_service.rs#L315-L355) · [License](https://github.com/openai/codex/blob/ec70888b9cf26069e10d4dc245b9425f17212b35/LICENSE) |
| DeepSeek Harness, commit `841f76d3c51966375ebed9b25512ebce4ac02079` | Design reference for observed versions and partial-failure reporting | MIT. [Source](https://github.com/deepseek-ai/deepseek-harness/blob/841f76d3c51966375ebed9b25512ebce4ac02079/packages/fs/fs-observation-policy/src/index.ts#L61-L102) · [License](https://github.com/deepseek-ai/deepseek-harness/blob/841f76d3c51966375ebed9b25512ebce4ac02079/LICENSE) |
| OpenAI Model Spec dataset, commit `89c260767c5a0a3a91a06dec77e3ab0306de768f` | Historical study reference only. Prompts and results are excluded from this package | The upstream repository describes it as public domain. [Dataset](https://github.com/openai/model_spec_dataset) · [Reference commit](https://github.com/openai/model_spec_dataset/commit/89c260767c5a0a3a91a06dec77e3ab0306de768f) |

Windows data-stream enumeration follows the documented [FindFirstStreamW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-findfirststreamw) and [FindNextStreamW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-findnextstreamw) interfaces via Python `ctypes`.

DracoAegis is licensed under the [MIT License](LICENSE). The referenced upstream projects keep their respective licenses.
