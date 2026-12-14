# PinTop

[简体中文](README.md)

PinTop is a gallery utility for Android 11 and later. It updates the last-modified time of local files so older screenshots, photos, animated images, and videos appear at the top of galleries sorted by modification time, newest first. File contents, photo EXIF data, and embedded video metadata stay intact.

## Usage

Select one or more items in your gallery, tap **Share**, and choose **PinTop**. If Android asks for permission to modify the files, tap **Allow**. When you share several items, PinTop preserves their relative order by their original modification times.

If your gallery sorts by capture date, switch to modification time to see the updated order. Some Android 11 devices restrict changes to files created by other apps.

## Updates

Open About in Settings and choose “检查更新” (Check for updates). Foreground checks run at most once per 24 hours; automatic failures stay silent. Updates compare versionCode, so a higher build with the same versionName is offered as a repair build. Skip applies only to that build; manual checks ignore skip and throttling. About includes the display version, build code and Git commit.

Download opens the GitHub Release page for manual APK installation. GitHub connectivity is required. Older versions must first manually install a build containing this feature. See [release instructions](RELEASE.md) for APK metadata, existing debug signing and retry-safe release steps. Normal debug builds do not increment versionCode.
