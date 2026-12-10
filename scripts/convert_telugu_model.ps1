# Convert ARTPARK-IISc/whisper-large-v3-vaani-telugu (IISc Vaani, Apache-2.0) (Transformers format) into a faster-whisper (CTranslate2) model.
# Input : D:\atc\tools\hf\whisper-large-v3-vaani-telugu   (downloaded weights + tokenizer files)
# Output: %LOCALAPPDATA%\CutPilot\models\whisper-large-v3-vaani-telugu-ct2   (float16, ~3 GB)
# Needs the temporary converter environment D:\atc\tools\convert (torch CPU + transformers + ctranslate2).
$ErrorActionPreference = "Continue"  # the converter writes progress to stderr
$src = "D:\atc\tools\hf\whisper-large-v3-vaani-telugu"
$out = Join-Path $env:LOCALAPPDATA "CutPilot\models\whisper-large-v3-vaani-telugu-ct2"
$py = "D:\atc\tools\convert\Scripts\python.exe"

# faster-whisper reads tokenizer.json; the repo only ships vocab.json + merges.txt, so build it
& $py -c "from transformers import WhisperTokenizerFast as T; T.from_pretrained(r'$src').save_pretrained(r'$src'); print('tokenizer.json written')"
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
& "D:\atc\tools\convert\Scripts\ct2-transformers-converter.exe" --model $src --output_dir $out `
  --copy_files tokenizer.json preprocessor_config.json --quantization float16 2>&1 | Where-Object { $_ -notmatch "Loading weights" }
if ($LASTEXITCODE -ne 0) { throw "conversion failed" }
Get-ChildItem $out | Select-Object Name, Length
