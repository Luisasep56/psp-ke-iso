[app]
title = Folder to ISO
package.name = foldertoiso
package.domain = org.foldertoiso
source.dir = .
source.include_exts = py
version = 1.5
presplash.filename = %(source.dir)s/icon.png
android.presplash_color = #1c2b3a
icon.filename = %(source.dir)s/icon.png
requirements = python3,kivy,pyjnius,android
orientation = portrait
fullscreen = 0
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
