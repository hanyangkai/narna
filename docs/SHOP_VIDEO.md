# Shop video: cut and join a shop's own footage

Page: Bán hàng > Nội dung > Cắt ghép video (`/social-business?tab=videos`). Attaching a video in the main chat opens it too.

1. The owner uploads clips (sent in pieces) and says what they want, or picks a style.
2. Gemini writes the spoken words with timings; the shop's model writes a cut plan as JSON.
3. `plan.validate` clamps the plan. A number on screen must come from the request or the shop data, otherwise the line is dropped and the owner is told.
4. ffmpeg renders it: cut, join, remove silence, frame, speed, subtitles, text, loudness.
5. The owner previews, asks for changes (each change revises the previous plan), then posts to Facebook or Instagram.

When the model is unavailable, `plan.fallback` reads common words in the request instead.

Code: `web/backend/app/shop/video/`. One worker thread renders one video at a time inside the API process.

| Variable | Default | Meaning |
| --- | --- | --- |
| `NANA_VIDEO_ROOT` | `$UAP_TENANT_ROOT/_shop_video` | where files are kept |
| `NANA_VIDEO_MAX_FILE_MB` | 300 | size of one upload |
| `NANA_VIDEO_MIN_FREE_DISK_MB` | 5000 | uploads and renders stop below this |
| `NANA_VIDEO_THREADS` | 2 | ffmpeg threads |
| `NANA_VIDEO_STT_MODEL` | the shop's Gemini model | model that listens to speech |

Limits (edits a month / storage): free 5 / 500 MB, after the first top-up 60 / 3 GB. Shops still on an old monthly plan: Pro 60 / 3 GB, Pro+ 200 / 8 GB. Originals are deleted after 7 days, finished videos after 30.

Facebook and Instagram download the file from a signed link that expires after 24 hours, so `NANA_SHOP_API_URL` must be reachable from the internet and `NANA_SHOP_SECRET_KEY` must be set.
