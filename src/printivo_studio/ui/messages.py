"""Texts that come from Python (status, stages, errors, facts). Interface texts live in i18n/*.json.
Each entry: key -> (Persian, English)."""
from __future__ import annotations

import re

TEXTS: dict[str, tuple[str, str]] = {
    # job stages
    "stage_waiting": ("در صف", "Waiting"),
    "stage_models": ("آماده‌سازی موتور هوشمند", "Starting the smart engine"),
    "stage_matting": ("جدا کردن شما از اتاق", "Separating you from the room"),
    "stage_compositing": ("قرار دادن شما در استودیو", "Placing you in the studio"),
    "stage_joining": ("چسباندن بخش‌ها و صدای اصلی", "Joining the parts and the original sound"),
    "stage_export": ("ساخت خروجی نهایی", "Rendering the final video"),
    "stage_verify": ("بررسی فایل خروجی", "Checking the finished file"),
    "stage_bring_back": ("برگرداندن بخش‌های گم‌شده بدن", "Bringing back lost parts of the body"),
    "stage_repair": ("اصلاح بخش مشکوک با روش دوم", "Repairing the part with a second method"),
    "stage_proxy": ("ساخت نسخه قابل پخش", "Making a playable copy"),
    "stage_upload": ("ارسال به سرویس ابری", "Sending to the cloud service"),
    "stage_cancel": ("در حال لغو کردن…", "Cancelling…"),
    "stage_cloud": ("پردازش در سرویس ابری", "Processing in the cloud"),
    "stage_download": ("دریافت نتیجه", "Receiving the result"),
    "kind_preview": ("پیش‌نمایش کوتاه", "Short preview"),
    "kind_full": ("پردازش کل ویدیو", "Full video"),
    "stage_check": ("اندازه‌گیری فریم‌ها", "Measuring the frames"),
    "kind_check": ("اندازه‌گیری کیفیت", "Quality measurement"),
    "ok_check": ("اندازه‌گیری تمام شد.", "The measurement is finished."),
    "ok_part": ("بخش اطراف همین لحظه با تنظیم‌های جدید آماده است. فایل نهایی در همهٔ فیلم همین تنظیم‌ها را دارد.",
                "The part around this moment is ready with the new settings. The final file uses them for the whole video."),
    "kind_repack": ("به‌روزرسانی پیش‌نمایش", "Updating the preview"),
    "kind_export": ("خروجی نهایی", "Final export"),
    "kind_reprocess": ("اصلاح بخش مشکوک", "Repairing a part"),
    "kind_proxy": ("نسخه قابل پخش", "Playable copy"),
    "kind_cloud": ("پردازش ابری", "Cloud processing"),
    # project status
    "status_new": ("تازه", "New"), "status_preparing": ("در حال آماده‌سازی", "Preparing"), "status_ready": ("آماده شروع", "Ready to start"),
    "status_preview": ("پیش‌نمایش آماده است", "Preview is ready"), "status_processed": ("پردازش شده", "Processed"),
    "status_exported": ("خروجی گرفته شده", "Exported"), "status_failed": ("نیاز به بررسی", "Needs attention"),
    "queue_queued": ("در صف", "Waiting"), "queue_running": ("در حال اجرا", "Running"), "queue_paused": ("متوقف شده", "Paused"),
    # results
    "info_reading": ("ویدیو خوانده می‌شود…", "Reading the video…"),
    "ok_imported": ("ویدیو اضافه شد.", "The video was added."),
    "ok_preview": ("پیش‌نمایش آماده است. آن را با ویدیوی اصلی مقایسه کنید.", "The preview is ready. Compare it with the original."),
    "ok_full": ("کل ویدیو پردازش شد.", "The whole video is processed."),
    "ok_repack": ("پیش‌نمایش به‌روز شد.", "The preview is up to date."),
    "ok_export": ("خروجی ساخته و بررسی شد.", "The export is finished and checked."),
    "warn_export_checks": ("خروجی ساخته شد، ولی {n} بررسی مشکل دارد. جزئیات را ببینید.", "The export is finished, but {n} checks found a problem. See the details."),
    "ok_reprocess": ("این بخش بهتر شد (پرش لبه از {a} به {b}).", "This part got better (edge flicker from {a} to {b})."),
    "info_reprocess_same": ("روش دوم بهتر نبود، پس نسخه قبلی ماند. با قلم اصلاح کنید.", "The second method was not better, so the earlier version stays. Use the brush instead."),
    "err_export_waiting": ("ذخیره شروع نشد. لطفاً دوباره شروعش کنید.", "The export was not started. Please start it again."),
    "info_correcting": ("اصلاح در حال اعمال است…", "Applying the correction…"),
    "ok_correction": ("اصلاح روی {n} فریم اعمال شد.", "The correction was applied to {n} frames."),
    "ok_deleted": ("پروژه حذف شد. ویدیوی اصلی شما دست‌نخورده است.", "The project was removed. Your original video was not touched."),
    "ok_backgrounds": ("{n} پس‌زمینه اضافه شد.", "{n} backgrounds were added."),
    "ok_cancelled": ("کار لغو شد. بخش‌های آماده نگه داشته شدند.", "The job was cancelled. Finished parts were kept."),
    "ok_proxy": ("نسخه قابل پخش آماده شد.", "The playable copy is ready."),
    "ok_diagnostics": ("فایل عیب‌یابی ساخته شد: {path}", "The diagnostics file was saved: {path}"),
    "ok_key_saved": ("کلید در Windows Credential Manager ذخیره شد.", "The key was saved in Windows Credential Manager."),
    "ok_key_removed": ("کلید پاک شد.", "The key was removed."),
    "ok_data_root": ("پوشه داده تغییر کرد. برنامه را ببندید و دوباره باز کنید.", "The data folder was changed. Close and reopen the app."),
    "info_in_queue": ("این کار از قبل در صف است.", "This job is already in the queue."),
    "info_queued": ("به صف اضافه شد.", "Added to the queue."),
    "info_resumed_many": ("کارهای نیمه‌تمام و صف از همان‌جا ادامه پیدا می‌کنند.", "The unfinished job and the waiting ones continue where they stopped."),
    "info_resumed": ("کار نیمه‌تمام از همان‌جا ادامه پیدا می‌کند.", "The unfinished job continues where it stopped."),
    "note_cpu_fallback": ("کارت گرافیک این کار را نپذیرفت. کار با پردازنده ادامه دارد و کندتر است. کیفیت تغییر نمی‌کند.", "The graphics card refused this job. The processor continues, more slowly. The quality does not change."),
    # problems
    "err_unexpected": ("خطای پیش‌بینی‌نشده. جزئیات در فایل گزارش نوشته شد.", "Unexpected problem. Details are in the log file."),
    "err_memory": ("حافظه کافی نیست. چند برنامه را ببندید و دوباره ادامه دهید.", "Not enough memory. Close some programs and continue."),
    "err_disk": ("فضای دیسک کافی نیست: {need_gb} گیگابایت لازم است، {free_gb} گیگابایت آزاد است.", "Not enough disk space: {need_gb} GB needed, {free_gb} GB free."),
    "err_source_missing": ("ویدیوی اصلی پیدا نشد. جای جدید آن را نشان دهید.", "The original video was not found. Show its new place."),
    "err_source_changed": ("این فایل با ویدیوی قبلی فرق دارد.", "This file differs from the earlier video."),
    "err_studio_missing": ("اول یک استودیو انتخاب کنید.", "Choose a studio first."),
    "err_model_missing": ("فایل موتور هوشمند پیدا نشد. برنامه را دوباره نصب کنید.", "The engine file is missing. Install the app again."),
    "err_not_processed": ("اول کل ویدیو را پردازش کنید.", "Process the whole video first."),
    "err_part_too_long": ("این بخش برای اصلاح خودکار بلند است (حداکثر ۴ ثانیه).", "This part is too long for the automatic repair (4 seconds at most)."),
    "err_frames": ("تعداد فریم‌های خوانده‌شده درست نبود. کار متوقف شد تا فریمی گم نشود.", "The number of frames read was wrong. The job stopped so that no frame gets lost."),
    "err_not_video": ("این فایل ویدیوی قابل خواندن نیست.", "This file is not a readable video."),
    "err_worker": ("پردازش ناگهان قطع شد. دوباره شروعش کنید؛ بخش‌های ذخیره‌شده نگه داشته شده‌اند و حداکثر چند ثانیه از فیلم دوباره ساخته می‌شود.",
                   "Processing stopped suddenly. Start it again: the saved parts are kept and at most a few seconds of the video are made again."),
    "err_project_in_use": ("یک پنجرهٔ دیگر Zamineo روی همین پروژه کار می‌کند. آن را ببندید و دوباره شروع کنید.", "Another Zamineo window is working on this project. Close it and start again."),
    "note_memory": ("حافظهٔ کامپیوتر تقریباً پر است. کار کمی می‌ایستد و آرام‌تر ادامه می‌دهد؛ کیفیت تغییر نمی‌کند. بستن برنامه‌های دیگر کمک می‌کند.",
                    "The memory of the computer is almost full. The job waits a moment and goes on more gently; the quality does not change. Closing other programs helps."),
    "err_busy": ("این پروژه یک کار در حال اجرا دارد. اول آن را متوقف کنید.", "This project has a running job. Stop it first."),
    "err_play": ("پخش این فایل ممکن نشد.", "This file could not be played."),
    "err_still": ("تصویر زنده ساخته نشد. پیش‌نمایش کوتاه را امتحان کنید.", "The live picture could not be made. Try the short preview."),
    "err_folder": ("این پوشه قابل نوشتن نیست.", "This folder is not writable."),
    "err_drive_missing": ("درایو پوشه داده وصل نیست: {path}", "The drive of the data folder is not connected: {path}"),
    "warn_low_ram": ("حافظه آزاد کم است ({gb} گیگابایت). پردازش ممکن است کند شود.", "Little free memory ({gb} GB). Processing may be slow."),
    "warn_low_disk": ("فضای آزاد کم است ({gb} گیگابایت).", "Little free disk space ({gb} GB)."),
    # facts
    "f_hdr": ("HDR", "HDR"), "f_dv": ("Dolby Vision", "Dolby Vision"), "f_vfr": ("نرخ فریم متغیر", "variable frame rate"),
    "f_no_audio": ("بدون صدا", "no sound"), "f_fps": ("فریم بر ثانیه", "fps"),
    "f_spatial": ("صدای فضایی آیفون قابل تبدیل نیست؛ صدای استریوی اصلی استفاده می‌شود.", "iPhone spatial audio cannot be converted; the original stereo track is used."),
    "dev_gpu": ("کارت گرافیک", "Graphics card"), "dev_cpu": ("پردازنده", "Processor"),
    "eta_h": ("{h} ساعت و {m} دقیقه", "{h} h {m} min"), "eta_m": ("{m} دقیقه", "{m} min"), "eta_s": ("کمتر از یک دقیقه", "less than a minute"),
    "eta_measuring": ("در حال اندازه‌گیری سرعت", "measuring the speed"),
    "est_about": ("حدود {t}", "about {t}"), "est_same": ("{t}", "{t}"), "est_same_first": ("{t} (تخمین اولیه)", "{t} (first estimate)"),
    "est_first": ("حدود {t} (تخمین اولیه)", "about {t} (first estimate)"),
    "est_slow": ("این کار روی این کامپیوتر حدود {t} طول می‌کشد. می‌توانید شب اجرا کنید؛ اگر برنامه را ببندید، بعداً از همان فریم ادامه می‌دهد.",
                 "This job takes about {t} on this computer. You can run it overnight; if you close the program, it continues later from the same picture."),
    "est_slow_other": ("با این موتور حدود {t} طول می‌کشد. موتور ویدیویی پایدار همین ویدیو را در حدود {s} تمام می‌کند.",
                       "This engine takes about {t}. The stable video engine finishes the same video in about {s}."),
    "size_small": ("ویدیوی شما کوچک است ({size}).", "Your video is small ({size})."),
    "size_limited": ("ویدیوی شما کوچک است ({size})، پس برش با 1080p انجام می‌شود، نه 4K. در آزمایش ما 4K برای ویدیوی کوچک فقط حدود ۲ درصد دقیق‌تر بود، ولی با موتور لبهٔ دقیق چند برابر طول می‌کشد.",
                     "Your video is small ({size}), so the cut is made at 1080p, not 4K. In our test 4K was only about 2 percent more exact for a small video, but takes several times longer with the finer edge engine."),
    "size_original": ("برای تصویر واضح‌تر، فایل اصلی را مستقیم از گوشی موبایل بیاورید (مثلاً با کابل)، نه از پیام‌رسان.",
                      "For a sharper picture, bring the original file straight from the phone (by cable, for example), not through a messenger."),
    "disk_text": ("حدود {gb} گیگابایت فضای موقت", "about {gb} GB of temporary space"),
    "size_of": ("{a} از {b}", "{a} of {b}"),
    "gb": ("گیگابایت", "GB"), "mb": ("مگابایت", "MB"),
    # quality issues
    "qc_summary": ("{n} فریم بررسی شد. {m} بخش مشکوک پیدا شد.", "{n} frames checked. {m} suspicious parts found."),
    "qc_clean": ("{n} فریم بررسی شد. مورد مشکوکی پیدا نشد. بررسی خودکار همه‌چیز را نمی‌بیند؛ خودتان هم نگاه کنید.",
                 "{n} frames checked. Nothing suspicious found. Automatic checks cannot see everything, so look yourself too."),
    "qc_repaired": ("{n} جا که در حرکت سریع بخشی از بدن گم شده بود، خودکار اصلاح شد.", "{n} place(s) where a quick movement had lost a part of the body were repaired automatically."),
    # quality presets
    "preset_fast": ("سریع", "Fast"), "preset_fast_d": ("ماسک 720p. برای امتحان سریع.", "720p matte. For quick tests."),
    "preset_balanced": ("متعادل", "Balanced"), "preset_balanced_d": ("ماسک 1080p. پیشنهاد ما برای این کامپیوتر.", "1080p matte. Recommended for this computer."),
    "preset_best": ("بهترین", "Best"), "preset_best_d": ("ماسک 4K. چند برابر کندتر؛ برای ویدیوی 4K.", "4K matte. Several times slower; for 4K videos."),
}


def merge(language: str, *sources: dict) -> dict[str, str]:
    i = 0 if language == "fa" else 1
    out = {k: v[i] for k, v in TEXTS.items()}
    for s in sources:
        for k, v in s.items():
            out[k] = v if isinstance(v, str) else v[i] if isinstance(v, tuple) else v[language]
    return out


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def digits(text: str, language: str) -> str:
    """Persian digits, except inside names such as H.264, 4K, mp4 or bt709."""
    if language != "fa":
        return text
    text = re.sub(r"(?<=\d)x(?=\d)", "×", text)
    return _WORD.sub(lambda m: m[0] if re.search("[A-Za-z]", m[0]) else m[0].translate(_FA), text)
