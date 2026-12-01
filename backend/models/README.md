# Face model assets

PixelAi uses OpenCV Zoo's YuNet detector and SFace recognizer. The project
downloads the model files into this directory at setup time; the `.onnx` files
are ignored by Git.

Run from the project root:

```powershell
.\.venv\Scripts\python.exe backend\scripts\download_face_models.py
```

The downloader pins OpenCV Zoo revision
`48b10fa505aeb51fbd127fc60a5c660040e823b7`, verifies each model's SHA-256 and
byte size against its Git LFS object, and places the matching license files in
`licenses/`.

- YuNet detector: MIT; its model directory licenses all files under that
  license. See the [model card](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/README.md)
  and [license](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/LICENSE).
- SFace recognizer: Apache 2.0; its model directory licenses all files under
  that license. See the [model card](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface/README.md)
  and [license](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface/LICENSE).

Do not substitute InsightFace's bundled pretrained weights without obtaining a
separate commercial license: InsightFace identifies those weights as
non-commercial research only. Re-check upstream license terms before
redistributing model files or deploying them in another jurisdiction.
