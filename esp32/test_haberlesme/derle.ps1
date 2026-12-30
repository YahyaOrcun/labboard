# Asil yazilimi (firmware/Core/Src/main.c) ve ESP koprusunu derler.
#   .\derle.ps1                derle
#   .\derle.ps1 -Yukle         derle, iki karta da yukle
#   .\derle.ps1 -Yukle -Yalniz stm   (ya da esp) yalnizca birini
#   .\derle.ps1 -Test ...      asil yazilim yerine devresiz haberlesme testi (stm32_test)
param([switch]$Yukle, [switch]$Test, [ValidateSet('ikisi', 'stm', 'esp')][string]$Yalniz = 'ikisi', [string]$EspPort = 'COM16')
$ErrorActionPreference = 'Stop'
$kok = $PSScriptRoot
$esp = Split-Path $kok
$proje = Join-Path (Split-Path $esp) 'firmware'
$cikti = Join-Path $kok 'derleme'
New-Item -ItemType Directory -Force $cikti | Out-Null

function Find-Tool($desen) {
  $b = Get-Item "C:\ST\STM32CubeIDE_*\STM32CubeIDE\plugins\$desen" | Where-Object PSIsContainer | Sort-Object Name | Select-Object -Last 1
  if (-not $b) { throw "Bulunamadi: $desen" }
  Join-Path $b.FullName 'tools\bin'
}
function Assert-Ok($is) { if ($LASTEXITCODE -ne 0) { throw "$is basarisiz (kod $LASTEXITCODE)" } }

# --- STM32 ---
$gcc = Find-Tool '*externaltools.gnu-tools-for-stm32*'
$orta = '-mcpu=cortex-m4', '-mthumb', '-mfpu=fpv4-sp-d16', '-mfloat-abi=hard', '-DSTM32F303xE', '-Wall', '-ffunction-sections', '-fdata-sections',
  '--specs=nano.specs', "-I$proje\Drivers\CMSIS\Include", "-I$proje\Drivers\CMSIS\Device\ST\STM32F3xx\Include"
$ortak = "$proje\Core\Src\system_stm32f3xx.c", "$proje\Core\Src\syscalls.c", "$proje\Core\Src\sysmem.c", "$proje\Core\Startup\startup_stm32f303retx.s"
if ($Test) {
  $ad = 'stm32_test'
  $ozel = @('-O2', '-Wextra', "$kok\stm32_test\main.c")
} else {
  # CubeIDE'nin Debug ayarlariyla ayni: -O0, ayni HAL dosyalari
  $ad = 'process_voll2'
  $hal = Get-ChildItem "$proje\Drivers\STM32F3xx_HAL_Driver\Src\*.c" | Where-Object Name -notlike '*_template.c' | ForEach-Object FullName
  $ozel = @('-O0', '-g3', '-std=gnu11', '-DDEBUG', '-DUSE_HAL_DRIVER', "-I$proje\Core\Inc", "-I$proje\Drivers\STM32F3xx_HAL_Driver\Inc",
    "$proje\Core\Src\main.c", "$proje\Core\Src\stm32f3xx_hal_msp.c", "$proje\Core\Src\stm32f3xx_it.c") + $hal
}
$elf = Join-Path $cikti "$ad.elf"
$bin = Join-Path $cikti "$ad.bin"
if ($Yalniz -ne 'esp') {
  & "$gcc\arm-none-eabi-gcc.exe" @orta @ozel @ortak "-T$proje\STM32F303RETX_FLASH.ld" '-Wl,--gc-sections' -lm -o $elf
  Assert-Ok 'STM32 derleme'
  & "$gcc\arm-none-eabi-size.exe" $elf
  & "$gcc\arm-none-eabi-objcopy.exe" -O binary $elf $bin
  Assert-Ok 'STM32 bin'
}

# --- Arayuz: tek dosya, sikistirilmis ---
$web = Join-Path $esp 'esp_arayuz'
$utf = New-Object Text.UTF8Encoding $false
$html = [IO.File]::ReadAllText("$web\index.html", $utf)
$html = $html.Replace('<link rel="stylesheet" href="stil.css">', '<style>' + [IO.File]::ReadAllText("$web\stil.css", $utf) + '</style>')
foreach ($m in [regex]::Matches($html, '<script src="([\w.]+)"></script>')) {
  $html = $html.Replace($m.Value, '<script>' + [IO.File]::ReadAllText((Join-Path $web $m.Groups[1].Value), $utf) + '</script>')
}
# Surum: acik kalan eski sayfa, ESP'deki yeni surumu boyle anlar
$surum = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($utf.GetBytes($html)), 0, 4).Replace('-', '').ToLower()
$html = $html.Replace('<title>', "<meta name=`"surum`" content=`"$surum`"><title>")
$ms = New-Object IO.MemoryStream
$gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionLevel]::Optimal, $true)
$b = $utf.GetBytes($html); $gz.Write($b, 0, $b.Length); $gz.Close()
$veri = $ms.ToArray()
$satir = for ($i = 0; $i -lt $veri.Length; $i += 32) { ($veri[$i..([Math]::Min($i + 31, $veri.Length - 1))] -join ',') + ',' }
[IO.File]::WriteAllText("$kok\esp32_test\arayuz.h", "// derle.ps1 uretir, elle degistirme`n#pragma once`n#define ARAYUZ_SURUM `"$surum`"`nstatic const uint8_t ARAYUZ_GZ[] = {`n" + ($satir -join "`n") + "`n};`n", $utf)
"Arayuz: $($b.Length) bayt -> $($veri.Length) bayt"

# --- ESP32-C3 ---
$cli = "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
$kart = 'esp32:esp32:esp32c3:CDCOnBoot=cdc'
if ($Yalniz -ne 'stm') {
  & $cli compile --fqbn $kart --warnings default --output-dir "$cikti\esp32" "$kok\esp32_test"
  Assert-Ok 'ESP32 derleme'
}

if ($Yukle -and $Yalniz -ne 'esp') {
  $prog = Find-Tool '*externaltools.cubeprogrammer*'
  & "$prog\STM32_Programmer_CLI.exe" -c port=SWD mode=UR -w $bin 0x08000000 -v -rst
  Assert-Ok 'STM32 yukleme'
}
if ($Yukle -and $Yalniz -ne 'stm') {
  & $cli upload --fqbn $kart -p $EspPort --input-dir "$cikti\esp32" "$kok\esp32_test"
  Assert-Ok 'ESP32 yukleme'
}
'Tamam.'
