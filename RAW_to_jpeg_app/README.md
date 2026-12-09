# RAW to jpeg
A stylistic digital image rendering software.

Desktop application source, version 1.0 / Lumix engine Gen 1.1. Windows 11 x64 is the intended target. This archive is NOT a compiled Windows executable. It does not require a Python installation once the portable Windows build has been produced.

## Build using GitHub Actions (recommended)
1. Extract this archive. Create a private GitHub repository (no reference photos or private data need to be uploaded).
2. Upload the CONTENTS of the RAW_to_jpeg_app folder to the root of the repository, including the hidden `.github/workflows/build-windows.yml` file. GitHub's web upload may omit hidden directories; use Git or create the workflow file manually if necessary.
3. In the repository Actions tab, open **Build RAW to jpeg for Windows**, choose Run workflow, and run it on the default branch. A push also triggers the build.
4. Once the workflow succeeds, download **RAW-to-jpeg-Windows-x64** from the run's Artifacts section. Extract the whole artifact and double-click `RAW to jpeg.exe`. Keep `_internal` beside the executable. You may make a desktop shortcut. No console or separate Python installation is needed to run the packaged app.

The workflow packages on Windows, runs the engine tests, starts the GUI offscreen at 150% scaling, and smoke-tests the frozen executable. These checks have been authored but not executed in the current environment. The executable is unsigned; Windows may show a SmartScreen warning. Verify the source and build provenance before running an unsigned application.

## Alternative local Windows build
Install 64-bit Python 3.12 and run `build_windows.bat` in the extracted project. It creates a virtual environment and builds `dist/RAW to jpeg/RAW to jpeg.exe`. Keep the complete `dist/RAW to jpeg` folder together. Building requires internet access to install dependencies; normal rendering is offline. This is a portable app, not an installer.

## Using the application
- Import individual CR2 photos with IMPORT or +, drag files/folders into the window, or use File > Import folder. Select multiple queue items with Ctrl/Shift.
- Original displays neutral RAW development, not unprocessed sensor data or the embedded JPEG. Select I, II or III using the dial; selecting a new level renders the current photo. RENDER renders the selected items. Select all with Ctrl+A in the queue to batch render.
- Scroll to zoom, drag to pan, double-click to fit. Views synchronize position and zoom when both display an image.
- EXPORT writes selected photos already rendered at the current intensity; File > Export all rendered exports all marked photos at that intensity. The destination is selected each time and remembered. Full-resolution images are re-rendered during export. Existing JPEG names receive numeric suffixes. The originals are never intentionally overwritten.
- Settings controls JPEG quality (default 95). Basic camera/exposure metadata is retained where Pillow can read the CR2 EXIF; GPS and RAW offsets are not copied. JPEGs have an embedded sRGB profile.
- Cancel stops after the current image; it cannot interrupt LibRaw mid-decode. The app remains responsive during render/export, but importing very large folders may briefly block while thumbnails are loaded.

## Rendering levels
I is the Lumix reference-matching TARGET (100%); II enhanced (150%); III stylized (200%). Saturation and tone strengths are capped separately to limit clipping. Gen 1.1 uses a feathered hue-selective blue correction, selective blue/green saturation, stronger overall chroma/contrast, and more localized bloom. The blue hue direction is supported by existing aligned samples, but most remaining adjustments are provisional. No claim of a 1:1 colour match. Some scenes still have darker shadows than the target. The existing calibration_report.json is the Gen 1 measurement, NOT validation of Gen 1.1. Camera-specific optics, exposure, white balance and sensor differences remain. Dedicated lens/CA corrections and highlight reconstruction are not implemented. Preview/export are approximate matches; preview uses downsampled linear RAW. Display ICC monitor conversion is not implemented.

## Local tests and limitations
Four engine unit tests passed on Linux. Two real Canon CR2 files were decoded/rendered with the Linux LibRaw fallback; a 4770 x 3178 JPEG was exported. PySide6/rawpy could not be installed here, so GUI and Windows/rawpy execution have not been verified locally. The build workflow must succeed before treating the Windows package as tested; physical Windows 11 and high-DPI visual testing remain necessary. The interface follows the approved analog monochrome layout; the gradients and engraved-style control labels are approximations rather than pixel-identical mockup textures. Native start-menu shortcuts/installer not provided. No GitHub repository was created or modified. No calibration image files are bundled. 

## Source structure
main.py — Qt interface, background jobs, queue, export and preferences
engine.py — rendering pipeline and JPEG output
raw_decode.py — rawpy / Linux LibRaw fallback
lumix_profile.json — independent profile settings
calibrate.py, calibration_report.json — existing calibration tools and Gen 1 measurement report
render.py — optional command-line renderer
.github/workflows/build-windows.yml — Windows CI build and smoke tests
build_windows.bat — local Windows build fallback
tests/test_engine.py — unit tests
