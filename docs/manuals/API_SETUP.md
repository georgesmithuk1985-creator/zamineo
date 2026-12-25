# Cloud services: setup

The app works completely without the cloud. Cloud services are an extra. Prices and rules were read from the official
pages on 2026-12-23 and can change; the app asks fal.ai for the current unit price before every job.

## The rules of the app

1. The monthly limit is 0 at first. With 0, paid jobs are blocked.
2. Before every job you see the service, what is sent, where it goes, how long it is kept and the price. Two boxes must
   be ticked: one for sending, one for the cost. One approval is worth one job.
3. Sent is only the picture of the chosen part. No sound, no file name, no recording place. The original file is only read.
4. If the app is closed or the internet fails, a job that was sent continues later by its number. It is not sent and not
   paid a second time.
5. Keys are stored only in Windows Credential Manager. The app shows the last four characters and removes keys from its logs.

Amounts are estimates, except when the service itself reports the charged amount.

## Services

| Service | For | Price | 10 minutes at 30 fps |
|---|---|---|---|
| VEED on fal.ai | whole videos | $0.0225 per 30 frames, with refined edges | $13.50 |
| Bria on fal.ai | pieces under 30 seconds, under 4000 pixels | $0.14 per second | not possible |
| Own GPU server | whole videos with the app's own engine | billed by the rental company per hour | depends on the machine |
| Google AI Studio | background pictures only | about $0.11 per 4K picture, plus a little for text | |

Sources: https://fal.ai/models/veed/video-background-removal , https://fal.ai/models/bria/video/background-removal ,
https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3

### fal.ai (VEED and Bria, one key)

1. Create an account at https://fal.ai and add credit. fal.ai works with prepaid credit.
2. Create a key at https://fal.ai/dashboard/keys . The normal API permission is enough. The charged amount is only visible
   to a key with billing permission; with a normal key the app keeps showing its estimate.
3. In the app: Settings, Online services, paste the key, press Save and then Test connection. The test reads the price list and is free. It cannot
   see your balance.
4. Set the monthly limit in Settings, Budget.

How long data is kept: files at fal.ai are public by link and stay forever unless one asks for something else. The app
asks for private files, deletion of the clip after 24 hours and of the result after 72 hours, and requests deletion right
after the download. fal.ai keeps the history of requests (links and settings, no pictures) for 90 days. The model pages do
not say how long VEED and Bria themselves keep data.
Sources: https://fal.ai/docs/documentation/model-apis/file-access-controls ,
https://fal.ai/docs/documentation/model-apis/media-expiration

Failed requests are not billed: https://fal.ai/docs/documentation/model-apis/pricing

### Own GPU server

See `cloud_worker/README.md`. In the app enter the address (https) and the token. The limit of the app does not count this
cost, because only the rental company knows it. Example prices of Runpod: RTX 4090 $0.89 and RTX 5090 $1.39 per hour
(https://www.runpod.io/pricing).

### Google AI Studio

1. Create a key at https://aistudio.google.com/apikey and activate billing. The picture model has no free tier.
2. Paste it in the app, press Save and then Test connection. Google says this free test does not prove that billing is active.
3. In the studio library choose Make with AI, describe the room and approve the price.

Only the description is sent. The app asks Google not to store the request. With the paid service Google does not use it
for training, but keeps it for a limited time to detect misuse; the number of days is not stated
(https://ai.google.dev/gemini-api/terms). The pictures carry the invisible SynthID mark.

## Problems

| Message | What to do |
|---|---|
| The service did not accept this key | Copy the key again, without spaces |
| Not enough credit | Add credit on the website of the service |
| First set a monthly spending limit | Settings, Budget, Monthly limit |
| It is not clear whether the service got the request | Press start again after half an hour. The app then asks the service; if it never got the request, nothing was charged |
| The result has a different number of frames | The result was not used, because picture and matte would not stay in step |

## For developers

- Prices, limits and texts: `src/printivo_studio/providers/fal.py`, `gemini.py`, `messages.py`. Each file names its sources.
- A new service is one subclass of `CloudMattingProvider` in `base.py` and one line in `service.py`.
- fal.ai and Google were tested against a local copy of their documented answers. Real requests were made only with an
  invalid key, to check the error handling. No paid job has been run yet.
