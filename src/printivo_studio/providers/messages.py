"""Every text of the library, credentials, budget and cloud modules, in simple Persian and English.

The controller merges MESSAGES into the interface texts, so no key here may repeat one of ui/messages.py."""
from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # --- names and purposes ---
    "name_own_server": {"fa": "سرور گرافیکی خودم", "en": "My own GPU server"},
    "purpose_matting": {"fa": "جدا کردن شخص از پس‌زمینه در فضای ابری، برای ویدیوی کامل",
                        "en": "Cuts the person out in the cloud, for whole videos"},
    "purpose_matting_short": {"fa": "جدا کردن شخص از پس‌زمینه در فضای ابری، فقط برای تکه‌های کوتاه‌تر از ۳۰ ثانیه",
                              "en": "Cuts the person out in the cloud, only for pieces shorter than 30 seconds"},
    "purpose_own_server": {"fa": "اجرای موتور همین برنامه روی کارت گرافیک اجاره‌ای یا کامپیوتر دیگر",
                           "en": "Runs this app's own engine on a rented graphics card or another PC"},
    "purpose_background": {"fa": "ساخت عکس پس‌زمینه استودیو از روی توضیح شما. برای جدا کردن شخص استفاده نمی‌شود.",
                           "en": "Makes a studio background picture from your description. Not used to cut people out."},
    "license_cloud": {"fa": "سرویس پولی. در صفحه مدل نوشته شده که استفاده تجاری مجاز است.",
                      "en": "Paid service. The model page says commercial use is allowed."},
    "license_own_server": {"fa": "همان مجوز موتور داخلی", "en": "Same licence as the built-in engine"},
    "license_gemini": {"fa": "ساخته‌شده با Google Gemini. نشانه نامرئی SynthID دارد.",
                       "en": "Made with Google Gemini. Contains the invisible SynthID mark."},

    # --- prices ---
    "price_veed": {"fa": "{price} دلار برای هر ۳۰ فریم (با لبه دقیق).", "en": "${price} per 30 frames (with refined edges)."},
    "price_bria": {"fa": "{price} دلار برای هر ثانیه.", "en": "${price} per second."},
    "price_own_server": {"fa": "شرکت اجاره‌دهنده ساعتی حساب می‌کند. برنامه این مبلغ را نمی‌بیند.",
                         "en": "The rental company charges by the hour. This app cannot see that amount."},
    "price_gemini": {"fa": "حدود {price} دلار برای هر عکس {size}.", "en": "About ${price} per {size} picture."},
    # The window prints "Estimated cost", "Estimated" and "Monthly limit" next to these, so they stay short.
    "cost_zero": {"fa": "بدون هزینه", "en": "No charge"},
    "cost_own_server": {"fa": "نامعلوم", "en": "Unknown"},
    "spent_about": {"fa": "حدود {usd}", "en": "about {usd}"},

    # --- what is sent, how long it is kept ---
    "sent_clip": {"fa": "تصویر ویدیو. بدون صدا، بدون نام فایل و بدون مکان فیلم‌برداری.",
                  "en": "The picture of the video. No sound, no file name, no recording place."},
    "sent_clip_detail": {
        "fa": "{seconds} ثانیه تصویر با اندازه {width}×{height}. صدا، نام فایل و مکان فیلم‌برداری فرستاده نمی‌شود.",
        "en": "{seconds} seconds of picture at {width}×{height}. Sound, file name and recording place are not sent."},
    "sent_prompt": {"fa": "فقط متن توضیح شما. هیچ عکس یا ویدیویی فرستاده نمی‌شود.",
                    "en": "Only your description. No picture and no video is sent."},
    "sent_prompt_detail": {"fa": "فقط متن توضیح شما. نتیجه یک عکس {pixels} است.",
                           "en": "Only your description. The result is one {pixels} picture."},
    "retention_fal": {
        "fa": "برنامه از fal.ai می‌خواهد فایل خصوصی باشد و ویدیو بعد از {upload_hours} ساعت و نتیجه بعد از {result_hours} ساعت پاک شود. "
              "بعد از دریافت هم درخواست پاک کردن می‌فرستد. fal.ai سابقه درخواست‌ها را ۹۰ روز نگه می‌دارد. "
              "مدت نگهداری در خود شرکت سازنده مدل در این صفحه‌ها نوشته نشده است.",
        "en": "The app asks fal.ai to keep the files private and to delete the clip after {upload_hours} hours and the result after "
              "{result_hours} hours. It also asks for deletion right after the download. fal.ai keeps the request history for 90 days. "
              "These pages do not say how long the maker of the model keeps data."},
    "retention_own_server": {
        "fa": "سرور ویدیو را بلافاصله بعد از پردازش و بقیه فایل‌ها را بعد از دریافت پاک می‌کند. "
              "اگر چیزی بماند، بعد از ۲۴ ساعت پاک می‌شود، به شرط این که سرور روشن باشد.",
        "en": "The server deletes the clip right after processing and the other files after the download. "
              "Anything left over is deleted after 24 hours, as long as the server is running."},
    "retention_gemini": {
        "fa": "برنامه از گوگل می‌خواهد درخواست ذخیره نشود. گوگل در سرویس پولی متن را برای آموزش استفاده نمی‌کند، "
              "ولی برای جلوگیری از سوءاستفاده مدت محدودی نگه می‌دارد. تعداد روز را ننوشته است.",
        "en": "The app asks Google not to store the request. With the paid service Google does not use it for training, "
              "but keeps it for a limited time to detect misuse. Google does not say how many days."},

    # --- connection test ---
    "status_no_key": {"fa": "هنوز وصل نشده", "en": "Not connected yet"},
    "status_not_tested": {"fa": "کلید ذخیره شده. هنوز آزمایش نشده.", "en": "Key saved. Not tested yet."},
    "test_ok_fal": {"fa": "کلید درست است. اعتبار حساب با این آزمایش رایگان دیده نمی‌شود.",
                    "en": "The key works. This free test cannot see your account balance."},
    "test_ok_gemini": {"fa": "کلید درست است. به گفته گوگل، این آزمایش رایگان فعال بودن پرداخت را ثابت نمی‌کند.",
                       "en": "The key works. Google says this free test does not prove that billing is active."},
    "test_ok_server": {"fa": "سرور آماده است. کارت گرافیک: {gpu}", "en": "The server is ready. Graphics card: {gpu}"},
    "test_ok_server_cpu": {"fa": "سرور جواب می‌دهد، ولی کارت گرافیک NVIDIA پیدا نشد. پردازش کند خواهد بود.",
                           "en": "The server answers, but no NVIDIA card was found. Processing will be slow."},

    # --- ledger ---
    "what_matting": {"fa": "جدا کردن پس‌زمینه، {seconds} ثانیه، {width}×{height}",
                     "en": "Background removal, {seconds} s, {width}×{height}"},
    "what_background": {"fa": "ساخت عکس پس‌زمینه", "en": "Background picture"},
    "state_quoted": {"fa": "فقط قیمت گرفته شد", "en": "Price only"},
    "state_approved": {"fa": "تأیید شده، هنوز فرستاده نشده", "en": "Approved, not submitted yet"},
    "state_submitted": {"fa": "در حال انجام در سرویس", "en": "Running at the service"},
    "state_finished": {"fa": "تمام شد", "en": "Finished"},
    "state_failed": {"fa": "انجام نشد", "en": "Not completed"},
    "state_unknown": {"fa": "نامشخص. جواب سرویس نرسید.", "en": "Unknown. The service's answer did not arrive."},

    # --- progress (stage_upload, stage_cloud and stage_download are in ui/messages.py) ---
    "stage_cloud_prepare": {"fa": "آماده کردن ویدیو برای ارسال", "en": "Preparing the clip"},
    "stage_cloud_check": {"fa": "بررسی و ذخیره نتیجه", "en": "Checking and storing the result"},
    "stage_cloud_cancel": {"fa": "در حال لغو", "en": "Cancelling"},
    "note_cloud_queued": {"fa": "در صف سرویس ({minutes} دقیقه)", "en": "Waiting in the service's queue ({minutes} min)"},
    "note_cloud_running": {"fa": "سرویس در حال کار است ({minutes} دقیقه). درصد پیشرفت اعلام نمی‌کند.",
                           "en": "The service is working ({minutes} min). It does not report a percentage."},
    "note_cloud_no_contact": {"fa": "ارتباط قطع است. کار در سرویس ادامه دارد و برنامه دوباره امتحان می‌کند.",
                              "en": "No connection. The job goes on at the service and the app keeps trying."},
    "note_picture_started": {"fa": "عکس در حال ساخته شدن است.", "en": "The picture is being made."},

    # --- notes ---
    "note_list_price": {"fa": "این قیمت در {date} از صفحه رسمی خوانده شده است.",
                        "en": "This price was read from the official page on {date}."},
    "note_price_changed": {"fa": "قیمت از {date} تا امروز تغییر کرده است. تخمین با قیمت تازه حساب شد.",
                           "en": "The price has changed since {date}. The estimate uses the new price."},
    "note_already_sent": {"fa": "این کار قبلاً فرستاده شده است. ادامه می‌دهیم و دوباره هزینه نمی‌شود.",
                          "en": "This job was sent before. We continue it, without a second charge."},
    "note_already_done": {"fa": "همین تکه قبلاً یک بار در این سرویس پردازش شده است. تأیید دوباره یعنی هزینه دوباره.",
                          "en": "This piece was already processed by this service. Approving again means paying again."},
    "note_server_cpu": {"fa": "این سرور کارت گرافیک NVIDIA ندارد و کند خواهد بود.",
                        "en": "This server has no NVIDIA card and will be slow."},
    "note_server_used_cpu": {"fa": "سرور بدون کارت گرافیک کار کرد و به همین دلیل کند بود. کیفیت فرقی ندارد.",
                             "en": "The server worked without a graphics card, so it was slow. The quality is the same."},
    "note_cloud_smaller": {"fa": "سرویس نتیجه را کوچک‌تر فرستاد ({width}×{height}). برنامه آن را بزرگ کرد.",
                           "en": "The service returned a smaller result ({width}×{height}). The app enlarged it."},
    "note_cloud_repeated": {"fa": "نتیجه {count} فریم کوتاه‌تر بود. فریم آخر تکرار شد.",
                            "en": "The result was {count} frame(s) short. The last frame was repeated."},
    "note_remote_not_deleted": {
        "fa": "سرویس پاک شدن فوری فایل‌ها را تأیید نکرد. فایل‌ها در زمان اعلام‌شده خودشان پاک می‌شوند.",
        "en": "The service did not confirm the immediate deletion. The files expire at the stated time."},
    "note_quality_kept": {"fa": "کیفیت پروژه روی {height}p برگشت، چون نتیجه ابری با همین اندازه خریده شده است.",
                          "en": "The project is back at {height}p, because the cloud result was bought in this size."},

    # --- errors: approval and money ---
    "err_not_approved": {"fa": "برای این کار تأیید شما لازم است. دوباره قیمت بگیرید.",
                         "en": "This needs your approval. Please ask for the price again."},
    "err_consent_missing": {"fa": "هر دو گزینه ارسال ویدیو و هزینه را تأیید کنید.",
                            "en": "Please agree to both the upload and the cost."},
    "err_quote_expired": {"fa": "این قیمت قدیمی شده است. دوباره قیمت بگیرید.",
                          "en": "This price is too old. Please ask again."},
    "err_already_approved": {"fa": "این قیمت قبلاً تأیید شده است.", "en": "This price was already approved."},
    "err_already_running": {"fa": "همین کار قبلاً فرستاده شده است. دوباره فرستاده نشد.",
                            "en": "The same job was already sent. It was not sent again."},
    "err_already_sent": {"fa": "درخواست قبلاً فرستاده شده است. دوباره فرستاده نشد.",
                         "en": "The request was already sent. It was not sent again."},
    "err_no_budget": {"fa": "اول در تنظیمات سقف هزینه ماهانه را مشخص کنید.",
                      "en": "First set a monthly spending limit in Settings."},
    "err_over_budget": {"fa": "این کار {needed} هزینه دارد و از سقف ماهانه {limit} رد می‌شود.",
                        "en": "This job costs {needed} and would go over the monthly limit of {limit}."},
    "err_budget_value": {"fa": "یک عدد درست برای سقف هزینه بنویسید.", "en": "Please enter a valid amount."},
    "err_price_unknown": {"fa": "قیمت این کار معلوم نیست، پس فرستاده نمی‌شود.",
                          "en": "The price is not known, so the job is not sent."},
    "err_price_higher": {"fa": "سرویس حالا {real} می‌خواهد، ولی شما {approved} را تأیید کردید. چیزی خرج نشد.",
                         "en": "The service now asks {real}, but you approved {approved}. Nothing was spent."},
    "err_unknown_request": {
        "fa": "معلوم نیست سرویس درخواست را گرفته یا نه. نیم ساعت بعد دوباره شروع را بزنید تا برنامه بررسی کند. "
              "برای جلوگیری از هزینه دوباره، چیزی دوباره فرستاده نشد.",
        "en": "It is not clear whether the service got the request. Press start again in half an hour and the app checks it. "
              "Nothing was sent again, to avoid a double charge."},
    "err_not_received": {"fa": "سرویس این درخواست را نگرفته بود، پس هزینه‌ای ندارد. می‌توانید دوباره شروع کنید.",
                         "en": "The service never got this request, so there is no charge. You can start again."},
    "err_cancel_too_late": {
        "fa": "کار قبل از لغو تمام شده بود و احتمالاً هزینه دارد. با زدن دوباره شروع، نتیجه را بدون هزینه جدید می‌گیرید.",
        "en": "The job finished before it could be cancelled and is probably charged. Press start again to fetch the result without a new charge."},
    "err_cancel_not_confirmed": {"fa": "درخواست لغو فرستاده شد، ولی سرویس هنوز تأیید نکرده است. ممکن است هزینه داشته باشد.",
                                 "en": "Cancelling was requested, but the service has not confirmed it. It may still be charged."},

    # --- errors: keys and connection ---
    "err_no_key": {"fa": "کلید این سرویس ذخیره نشده است.", "en": "No key is saved for this service."},
    "err_key_format": {"fa": "این متن شبیه کلید نیست. آن را دوباره کپی کنید.",
                       "en": "This does not look like a key. Please copy it again."},
    "err_key_invalid": {"fa": "سرویس این کلید را قبول نکرد.", "en": "The service did not accept this key."},
    "err_key_forbidden": {"fa": "این کلید اجازه این کار را ندارد.", "en": "This key is not allowed to do that."},
    "err_key_storage": {"fa": "ویندوز نتوانست کلید را نگه دارد ({reason}).", "en": "Windows could not store the key ({reason})."},
    "err_no_secure_storage": {"fa": "جای امن ویندوز برای کلیدها در دسترس نیست. کلید ذخیره نشد.",
                              "en": "The secure Windows key store is not available. No key was saved."},
    "err_no_credit": {"fa": "اعتبار حساب شما در این سرویس کافی نیست.", "en": "Your account there has not enough credit."},
    "err_no_connection": {"fa": "ارتباط با سرویس برقرار نشد. اینترنت را بررسی کنید.",
                          "en": "The service could not be reached. Please check the internet connection."},
    "err_service_down": {"fa": "سرویس الان مشکل دارد. کمی بعد دوباره امتحان کنید.",
                         "en": "The service has a problem right now. Please try again later."},
    "err_service_refused": {"fa": "سرویس درخواست را رد کرد: {reason}", "en": "The service refused the request: {reason}"},
    "err_too_many_requests": {"fa": "درخواست‌ها زیاد بود. کمی صبر کنید.", "en": "Too many requests. Please wait a moment."},
    "err_not_found_remote": {"fa": "سرویس چیزی با این مشخصات پیدا نکرد.", "en": "The service did not find this item."},
    "err_cloud_model_missing": {"fa": "کلید درست است، ولی این مدل برای حساب شما در دسترس نیست.",
                                "en": "The key works, but this model is not available for your account."},
    "err_bad_answer": {"fa": "جواب سرویس قابل فهم نبود.", "en": "The service's answer could not be understood."},
    "err_bad_url": {"fa": "نشانی سرور درست نیست.", "en": "The server address is not valid."},
    "err_https_needed": {"fa": "نشانی سرور باید با https شروع شود.", "en": "The server address must start with https."},
    "err_unexpected_host": {"fa": "سرویس به نشانی ناشناس {host} اشاره کرد. برای امنیت متوقف شد.",
                            "en": "The service pointed to an unknown address ({host}). Stopped for safety."},
    "err_no_url": {"fa": "نشانی سرور را وارد کنید.", "en": "Please enter the server address."},
    "err_not_our_server": {"fa": "در این نشانی سرور Zamineo پیدا نشد.", "en": "No Zamineo server was found at this address."},
    "err_server_version": {"fa": "نسخه سرور با برنامه هماهنگ نیست.", "en": "The server's version does not match this app."},
    "err_server_no_engine": {"fa": "این سرور موتور آماده ندارد. فایل مدل‌ها را روی آن بگذارید.",
                             "en": "This server has no engine ready. Put the model files on it."},
    "err_private_link": {"fa": "لینک خصوصی ساخته نشد، پس ویدیو برای پردازش فرستاده نشد.",
                         "en": "A private link could not be made, so the job was not sent."},
    "err_unknown_provider": {"fa": "این سرویس وجود ندارد.", "en": "This service does not exist."},
    "err_cloud_unexpected": {"fa": "خطای پیش‌بینی‌نشده در بخش ابری ({reason}). جزئیات در فایل گزارش است.",
                             "en": "Unexpected problem in the cloud part ({reason}). Details are in the log file."},

    # --- errors: video ---
    "err_too_long": {"fa": "این سرویس فقط تکه‌های کوتاه‌تر از {limit} ثانیه را قبول می‌کند. این تکه {seconds} ثانیه است.",
                     "en": "This service only takes pieces shorter than {limit} seconds. This one has {seconds}."},
    "err_too_large": {"fa": "اندازه تصویر باید کمتر از {limit} پیکسل باشد.",
                      "en": "The picture must be smaller than {limit} pixels."},
    "err_source_short": {"fa": "ویدیو کوتاه‌تر از حد انتظار است ({got} فریم به جای {expected}).",
                         "en": "The video is shorter than expected ({got} frames instead of {expected})."},
    "err_cloud_source_changed": {"fa": "فایل ویدیو بعد از گرفتن قیمت عوض شده است. دوباره قیمت بگیرید.",
                                 "en": "The video file changed after the price was shown. Please ask for the price again."},
    "err_cloud_failed": {"fa": "سرویس نتوانست این ویدیو را پردازش کند.", "en": "The service could not process this video."},
    "err_result_gone": {"fa": "نتیجه دیگر در سرویس نیست.", "en": "The result is no longer at the service."},
    "err_download_incomplete": {"fa": "دریافت نتیجه کامل نشد. دوباره شروع را بزنید، هزینه جدیدی ندارد.",
                                "en": "The download is incomplete. Press start again, there is no new charge."},
    "err_cloud_result_unreadable": {"fa": "فایل نتیجه خراب است.", "en": "The result file is damaged."},
    "err_cloud_no_alpha": {"fa": "نتیجه سرویس لایه شفافیت ندارد و قابل استفاده نیست.",
                           "en": "The result has no transparency layer and cannot be used."},
    "err_cloud_frame_count": {
        "fa": "نتیجه {got} فریم دارد، ولی باید {expected} فریم باشد. برای جلوگیری از ناهماهنگی استفاده نشد.",
        "en": "The result has {got} frames instead of {expected}. It was not used, because it would not stay in step."},
    "err_cloud_disk": {"fa": "فضای دیسک کافی نیست: {need} گیگابایت لازم است، {free} گیگابایت آزاد است. چیزی فرستاده نشد.",
                       "en": "Not enough disk space: {need} GB needed, {free} GB free. Nothing was sent."},
    "err_disk_write": {"fa": "نوشتن روی دیسک انجام نشد. فضای خالی را بررسی کنید.",
                       "en": "Writing to the disk failed. Please check the free space."},

    # --- errors: background picture ---
    "err_empty_prompt": {"fa": "بنویسید چه پس‌زمینه‌ای می‌خواهید.", "en": "Please describe the background you want."},
    "err_long_prompt": {"fa": "توضیح باید کمتر از {limit} حرف باشد.", "en": "The description must be shorter than {limit} characters."},
    "err_no_picture": {"fa": "گوگل برای این توضیح عکسی نفرستاد. متن را تغییر دهید.",
                       "en": "Google returned no picture for this description. Please change the text."},

    # --- errors: library ---
    "err_library_newer": {"fa": "این کتابخانه با نسخه جدیدتر برنامه ساخته شده است. برنامه را به‌روز کنید.",
                          "en": "This library was made by a newer version of the app. Please update the app."},
    "err_library_damaged": {"fa": "فایل کتابخانه خراب است یا باز نمی‌شود.", "en": "The library file is damaged or cannot be opened."},
    "err_not_found": {"fa": "این مورد پیدا نشد.", "en": "This item was not found."},
    "err_unsafe_delete": {"fa": "پوشه پروژه در جای درست خودش نیست. برای امنیت چیزی پاک نشد.",
                          "en": "The project folder is not where it should be. Nothing was deleted, for safety."},
    "err_folder_in_use": {"fa": "فایل‌های پروژه باز هستند. پخش را ببندید و دوباره امتحان کنید.",
                          "en": "Project files are still open. Close the player and try again."},
    "err_empty_name": {"fa": "یک نام بنویسید.", "en": "Please enter a name."},
    "err_category_exists": {"fa": "دسته «{name}» از قبل وجود دارد.", "en": "The category \"{name}\" already exists."},
    "err_builtin": {"fa": "موارد آماده برنامه را نمی‌شود پاک کرد.", "en": "Built-in items cannot be removed."},
    "err_background_type": {"fa": "این نوع فایل پشتیبانی نمی‌شود: {name}", "en": "This file type is not supported: {name}"},
    "err_file_missing": {"fa": "فایل پیدا نشد: {name}", "en": "File not found: {name}"},
    "err_picture_unreadable": {"fa": "این فایل باز نمی‌شود: {name}", "en": "This file cannot be opened: {name}"},
    "err_copy_failed": {"fa": "کپی کردن فایل انجام نشد: {name}", "en": "The file could not be copied: {name}"},
}


def text(key: str, language: str = "en", **params) -> str:
    entry = MESSAGES.get(key)
    if entry is None:                       # a key stored by another version of the app
        return key
    try:
        return entry["fa" if language == "fa" else "en"].format(**params)
    except (KeyError, IndexError):
        return entry["fa" if language == "fa" else "en"]


def explain(exc: BaseException, language: str = "en") -> str:
    """The text for any error of these modules. Technical details stay in the log."""
    key = getattr(exc, "key", None)
    if key not in MESSAGES:
        return text("err_cloud_unexpected", language, reason=type(exc).__name__)
    return text(key, language, **exc.params)
