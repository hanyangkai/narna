"""Cut and join a shop's own footage from a plain-language request.

Flow: upload clips -> the model writes a cut plan (JSON) -> the plan is validated -> ffmpeg renders it.
The model never writes ffmpeg arguments; it only fills the fields in `plan.py`.
"""
