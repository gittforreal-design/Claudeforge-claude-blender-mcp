# Waits until someone uses the "Ask Claude" menu in Blender, then prints what they asked and exits.
# Claude runs this in the background so that a request from Blender reaches the chat straight away.
$asks = Join-Path $PSScriptRoot "shots\asks.txt"
while ($true) {
    if ((Test-Path $asks) -and (Get-Item $asks).Length -gt 0) {
        Start-Sleep -Milliseconds 400          # let Blender finish writing
        $text = Get-Content $asks -Raw -Encoding utf8
        Remove-Item $asks -Force
        "ASK FROM BLENDER:"
        $text.Trim()
        exit 0
    }
    if (-not (Get-Process blender -ErrorAction SilentlyContinue)) { "Blender is closed."; exit 2 }
    Start-Sleep -Seconds 1
}
