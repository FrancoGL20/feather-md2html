# Generates Markdown to HTML Dual Sheet (.md -> HTML) vector icon assets:
# - assets/app_icon.png (256x256, transparent background)
# - assets/app_icon.ico (true multi-resolution ICO: 16, 24, 32, 48, 64, 256 px)
# Uses native Windows WPF (PresentationCore / WindowsBase) with zero external dependencies.

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName PresentationCore, WindowsBase

function New-Color([byte]$a, [byte]$r, [byte]$g, [byte]$b) {
    return [System.Windows.Media.Color]::FromArgb($a, $r, $g, $b)
}

function New-SolidBrush([byte]$a, [byte]$r, [byte]$g, [byte]$b) {
    $brush = New-Object System.Windows.Media.SolidColorBrush (New-Color $a $r $g $b)
    $brush.Freeze()
    return $brush
}

function New-LinearBrush($p1x, $p1y, $p2x, $p2y, $c1, $c2) {
    $brush = New-Object System.Windows.Media.LinearGradientBrush(
        $c1,
        $c2,
        (New-Object System.Windows.Point $p1x, $p1y),
        (New-Object System.Windows.Point $p2x, $p2y)
    )
    $brush.Freeze()
    return $brush
}

function New-Pen($brush, [double]$thickness, [bool]$roundCaps = $false) {
    $pen = New-Object System.Windows.Media.Pen($brush, $thickness)
    if ($roundCaps) {
        $pen.StartLineCap = [System.Windows.Media.PenLineCap]::Round
        $pen.EndLineCap = [System.Windows.Media.PenLineCap]::Round
        $pen.LineJoin = [System.Windows.Media.PenLineJoin]::Round
    }
    $pen.Freeze()
    return $pen
}

function New-RoundRect([double]$x, [double]$y, [double]$w, [double]$h, [double]$rx, [double]$ry) {
    $rect = New-Object System.Windows.Rect $x, $y, $w, $h
    $geom = New-Object System.Windows.Media.RectangleGeometry $rect, $rx, $ry
    $geom.Freeze()
    return $geom
}

function Render-IconBitmap([int]$size) {
    $visual = New-Object System.Windows.Media.DrawingVisual
    $dc = $visual.RenderOpen()

    try {
        $scale = $size / 256.0
        $scaleXf = New-Object System.Windows.Media.ScaleTransform $scale, $scale
        $scaleXf.Freeze()
        $dc.PushTransform($scaleXf)

        # ---- Back sheet: raw .md source (rotated -7 deg around 100, 125) ----
        $rotXf = New-Object System.Windows.Media.RotateTransform -7, 100, 125
        $rotXf.Freeze()
        $dc.PushTransform($rotXf)

        $backBrush = New-LinearBrush 0 0 0 1 (New-Color 255 0x1b 0x20 0x2b) (New-Color 255 0x10 0x13 0x1a)
        $backPen = New-Pen (New-SolidBrush 255 0x45 0x4f 0x66) 2.5
        $dc.DrawRoundedRectangle($backBrush, $backPen, (New-Object System.Windows.Rect 24, 24, 136, 176), 18, 18)

        # Markdown '#' glyph (crisp centered slanted bars)
        $hashPen = New-Pen (New-SolidBrush 255 0x8a 0xa3 0xd4) 5.5 $true
        $dc.DrawLine($hashPen, (New-Object System.Windows.Point 56, 46), (New-Object System.Windows.Point 50, 76))
        $dc.DrawLine($hashPen, (New-Object System.Windows.Point 70, 46), (New-Object System.Windows.Point 64, 76))
        $dc.DrawLine($hashPen, (New-Object System.Windows.Point 45, 56), (New-Object System.Windows.Point 77, 56))
        $dc.DrawLine($hashPen, (New-Object System.Windows.Point 43, 67), (New-Object System.Windows.Point 75, 67))

        # Raw Markdown text bars
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0x5c 0x67 0x80), $null, (New-Object System.Windows.Rect 46, 94, 68, 6), 3, 3)
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0x47 0x50 0x66), $null, (New-Object System.Windows.Rect 46, 110, 52, 6), 3, 3)
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0x47 0x50 0x66), $null, (New-Object System.Windows.Rect 46, 126, 60, 6), 3, 3)

        $dc.Pop() # pop rotation

        # ---- Smooth multi-layer drop shadow beneath front sheet (stays within canvas) ----
        for ($i = 10; $i -ge 1; $i--) {
            $pad = $i * 0.9
            $sx = 84 - ($i * 0.9) - ($pad * 0.4)
            $sy = 48 + ($i * 0.9) - ($pad * 0.35)
            $sw = 150 + ($pad * 0.8)
            $sh = 186 + ($pad * 0.7)
            $sr = 20 + ($pad * 0.6)
            $alpha = [byte](11 - $i + 5)
            $dc.DrawRoundedRectangle(
                (New-SolidBrush $alpha 0x04 0x05 0x08),
                $null,
                (New-Object System.Windows.Rect $sx, $sy, $sw, $sh),
                $sr,
                $sr
            )
        }

        # ---- Front sheet: compiled HTML page (clipped to rounded rect) ----
        $frontClip = New-RoundRect 84 48 150 186 20 20
        $dc.PushClip($frontClip)

        $frontBrush = New-LinearBrush 0 0 0.2 1 (New-Color 255 0x25 0x2b 0x38) (New-Color 255 0x15 0x19 0x22)
        $dc.DrawRoundedRectangle($frontBrush, $null, (New-Object System.Windows.Rect 84, 48, 150, 186), 20, 20)

        # Browser header bar
        $dc.DrawRectangle((New-SolidBrush 255 0x2f 0x37 0x47), $null, (New-Object System.Windows.Rect 84, 48, 150, 36))
        $dc.DrawLine(
            (New-Pen (New-SolidBrush 255 0x43 0x4e 0x66) 1.5),
            (New-Object System.Windows.Point 84, 84),
            (New-Object System.Windows.Point 234, 84)
        )

        # Status dots
        $dc.DrawEllipse((New-SolidBrush 255 0xc9 0x68 0x68), $null, (New-Object System.Windows.Point 102, 66), 3.5, 3.5)
        $dc.DrawEllipse((New-SolidBrush 255 0xc7 0x9c 0x54), $null, (New-Object System.Windows.Point 114, 66), 3.5, 3.5)
        $dc.DrawEllipse((New-SolidBrush 255 0x5b 0xa8 0x7b), $null, (New-Object System.Windows.Point 126, 66), 3.5, 3.5)

        # URL / title capsule
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0x19 0x1e 0x28), $null, (New-Object System.Windows.Rect 140, 61, 78, 10), 5, 5)

        # Compiled steel-blue hero card
        $heroBrush = New-LinearBrush 0 0 1 1 (New-Color 255 0x91 0xa9 0xd8) (New-Color 255 0x52 0x6b 0x9e)
        $dc.DrawRoundedRectangle($heroBrush, $null, (New-Object System.Windows.Rect 100, 98, 118, 48), 10, 10)
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0xf2 0xf5 0xfb), $null, (New-Object System.Windows.Rect 114, 112, 64, 7), 3.5, 3.5)
        $dc.DrawRoundedRectangle((New-SolidBrush 179 0xdc 0xe6 0xf8), $null, (New-Object System.Windows.Rect 114, 126, 88, 5), 2.5, 2.5)

        # Rendered editorial text lines
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0xc5 0xcd 0xdb), $null, (New-Object System.Windows.Rect 100, 159, 118, 7), 3.5, 3.5)
        $dc.DrawRoundedRectangle((New-SolidBrush 255 0x74 0x80 0x96), $null, (New-Object System.Windows.Rect 100, 174, 84, 7), 3.5, 3.5)

        # Bottom HTML code strip
        $dc.DrawRoundedRectangle(
            (New-SolidBrush 255 0x0f 0x12 0x19),
            (New-Pen (New-SolidBrush 255 0x38 0x42 0x57) 1.5),
            (New-Object System.Windows.Rect 100, 192, 118, 28),
            8,
            8
        )

        # Crisp vector '</>' glyph inside bottom strip
        $tagPen = New-Pen (New-SolidBrush 255 0x8c 0xa2 0xd0) 3.2 $true
        $slashPen = New-Pen (New-SolidBrush 255 0xee 0xf2 0xf8) 3.2 $true

        $leftChevron = New-Object System.Windows.Media.StreamGeometry
        $lc = $leftChevron.Open()
        $lc.BeginFigure((New-Object System.Windows.Point 149, 200), $false, $false)
        $lc.LineTo((New-Object System.Windows.Point 141, 206), $true, $false)
        $lc.LineTo((New-Object System.Windows.Point 149, 212), $true, $false)
        $lc.Close()
        $leftChevron.Freeze()
        $dc.DrawGeometry($null, $tagPen, $leftChevron)

        $dc.DrawLine(
            $slashPen,
            (New-Object System.Windows.Point 163, 198),
            (New-Object System.Windows.Point 155, 214)
        )

        $rightChevron = New-Object System.Windows.Media.StreamGeometry
        $rc = $rightChevron.Open()
        $rc.BeginFigure((New-Object System.Windows.Point 169, 200), $false, $false)
        $rc.LineTo((New-Object System.Windows.Point 177, 206), $true, $false)
        $rc.LineTo((New-Object System.Windows.Point 169, 212), $true, $false)
        $rc.Close()
        $rightChevron.Freeze()
        $dc.DrawGeometry($null, $tagPen, $rightChevron)

        $dc.Pop() # pop clip

        # Front sheet outer crisp border
        $frontBorderPen = New-Pen (New-SolidBrush 255 0x5f 0x6d 0x88) 2.8
        $dc.DrawRoundedRectangle($null, $frontBorderPen, (New-Object System.Windows.Rect 84, 48, 150, 186), 20, 20)

        $dc.Pop() # pop scale
    }
    finally {
        $dc.Close()
    }

    $rtb = New-Object System.Windows.Media.Imaging.RenderTargetBitmap $size, $size, 96, 96, ([System.Windows.Media.PixelFormats]::Pbgra32)
    $rtb.Render($visual)
    $rtb.Freeze()
    return $rtb
}

function Convert-BitmapToPngBytes($bitmap) {
    $encoder = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
    $encoder.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $ms = New-Object System.IO.MemoryStream
    try {
        $encoder.Save($ms)
        return $ms.ToArray()
    }
    finally {
        $ms.Dispose()
    }
}

function Convert-BitmapToIcoDibBytes($bitmap, [int]$size) {
    # Convert from premultiplied Pbgra32 to straight Bgra32 to avoid dark edge halos
    $conv = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap
    $conv.BeginInit()
    $conv.Source = $bitmap
    $conv.DestinationFormat = [System.Windows.Media.PixelFormats]::Bgra32
    $conv.EndInit()
    $conv.Freeze()

    $stride = $size * 4
    $pixels = New-Object byte[] ($stride * $size)
    $conv.CopyPixels($pixels, $stride, 0)

    $andStride = [int]([Math]::Floor(($size + 31) / 32) * 4)
    $andMask = New-Object byte[] ($andStride * $size)

    $ms = New-Object System.IO.MemoryStream
    $bw = New-Object System.IO.BinaryWriter $ms
    try {
        # BITMAPINFOHEADER (40 bytes)
        $bw.Write([uint32]40)            # biSize
        $bw.Write([int32]$size)          # biWidth
        $bw.Write([int32]($size * 2))    # biHeight (XOR + AND)
        $bw.Write([uint16]1)             # biPlanes
        $bw.Write([uint16]32)            # biBitCount
        $bw.Write([uint32]0)             # biCompression (BI_RGB)
        $bw.Write([uint32]($pixels.Length + $andMask.Length)) # biSizeImage
        $bw.Write([int32]0)              # biXPelsPerMeter
        $bw.Write([int32]0)              # biYPelsPerMeter
        $bw.Write([uint32]0)             # biClrUsed
        $bw.Write([uint32]0)             # biClrImportant

        # Bottom-up XOR pixel rows + AND mask (1 = transparent where alpha == 0)
        for ($y = $size - 1; $y -ge 0; $y--) {
            $rowOffset = $y * $stride
            $bw.Write($pixels, $rowOffset, $stride)

            $andRowOffset = ($size - 1 - $y) * $andStride
            for ($x = 0; $x -lt $size; $x++) {
                $alpha = $pixels[$rowOffset + ($x * 4) + 3]
                if ($alpha -eq 0) {
                    $byteIdx = $andRowOffset + [int]([Math]::Floor($x / 8))
                    $bitMask = [byte](0x80 -shr ($x % 8))
                    $andMask[$byteIdx] = [byte]($andMask[$byteIdx] -bor $bitMask)
                }
            }
        }

        $bw.Write($andMask)
        $bw.Flush()
        return $ms.ToArray()
    }
    finally {
        $bw.Dispose()
        $ms.Dispose()
    }
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pngPath = Join-Path $scriptDir "app_icon.png"
$icoPath = Join-Path $scriptDir "app_icon.ico"

$sizes = @(16, 24, 32, 48, 64, 256)
$entries = @()

foreach ($s in $sizes) {
    $bmp = Render-IconBitmap $s
    if ($s -eq 256) {
        $data = Convert-BitmapToPngBytes $bmp
        [System.IO.File]::WriteAllBytes($pngPath, $data)
    }
    else {
        $data = Convert-BitmapToIcoDibBytes $bmp $s
    }
    $entries += [PSCustomObject]@{
        Size = $s
        Data = $data
    }
}

# Build multi-resolution Windows .ico container
$icoMs = New-Object System.IO.MemoryStream
$icoBw = New-Object System.IO.BinaryWriter $icoMs
try {
    # ICONDIR header (6 bytes)
    $icoBw.Write([uint16]0)                 # idReserved
    $icoBw.Write([uint16]1)                 # idType (1 = icon)
    $icoBw.Write([uint16]$entries.Count)    # idCount

    $offset = 6 + (16 * $entries.Count)
    foreach ($entry in $entries) {
        $dimByte = if ($entry.Size -ge 256) { [byte]0 } else { [byte]$entry.Size }
        $icoBw.Write($dimByte)              # bWidth
        $icoBw.Write($dimByte)              # bHeight
        $icoBw.Write([byte]0)               # bColorCount
        $icoBw.Write([byte]0)               # bReserved
        $icoBw.Write([uint16]1)             # wPlanes
        $icoBw.Write([uint16]32)            # wBitCount
        $icoBw.Write([uint32]$entry.Data.Length) # dwBytesInRes
        $icoBw.Write([uint32]$offset)       # dwImageOffset
        $offset += $entry.Data.Length
    }

    $icoBw.Flush()
    foreach ($entry in $entries) {
        [byte[]]$buf = $entry.Data
        $icoMs.Write($buf, 0, $buf.Length)
    }
    $icoMs.Flush()
    [System.IO.File]::WriteAllBytes($icoPath, $icoMs.ToArray())
}
finally {
    $icoBw.Dispose()
    $icoMs.Dispose()
}

Write-Output "Iconos generados exitosamente: $pngPath y $icoPath (frames: $($sizes -join ', '))"
