# Printivo cloud worker

A small server that cuts the presenter out on a machine with an NVIDIA card. The app sends the picture of the video (no
sound, no file name), the server returns the matte. One clip at a time.

## What it does with your video

- Every call needs the token. Without it the server only answers `/healthz`.
- The clip is deleted as soon as it was processed, the matte as soon as the app has fetched it. Anything left over is
  deleted after 24 hours (`PRINTIVO_WORKER_TTL_H`), as long as the server is running.
- Stop the rented machine and delete its disk after use. The rental company charges by the hour, also while idle.

## Start on another PC with an NVIDIA card

Python 3.13, FFmpeg on PATH and a current NVIDIA driver are needed. In the main folder of the project:

    pip install -r cloud_worker/requirements.txt
    set PYTHONPATH=src
    set PRINTIVO_WORKER_TOKEN=<random text, at least 24 characters>
    python -m cloud_worker.server --host 127.0.0.1 --port 8765

A good token: `python -c "import secrets; print(secrets.token_urlsafe(32))"`

## Start in a container (rented machine)

    docker build -f cloud_worker/Dockerfile -t printivo-worker .
    docker run --gpus all -p 8765:8765 -e PRINTIVO_WORKER_TOKEN=<token> printivo-worker

Keep the image in a private registry.

## Connect the app

The app accepts `https://` addresses, and plain `http://` only for this PC itself. Two ways:

- Runpod: open HTTP port 8765 and use `https://<POD_ID>-8765.proxy.runpod.net`
  (https://docs.runpod.io/pods/configuration/expose-ports).
- Any machine with SSH: `ssh -N -L 8765:127.0.0.1:8765 user@machine`, then use `http://127.0.0.1:8765`.

Never open the port to the internet without HTTPS. The server can also use its own certificate: `--cert` and `--key`.

## Settings

| Variable | Meaning | Default |
|---|---|---|
| `PRINTIVO_WORKER_TOKEN` | token, at least 24 characters | none, required |
| `PRINTIVO_WORKER_DIR` | work folder | `worker_data` |
| `PRINTIVO_WORKER_TTL_H` | hours until everything is deleted | 24 |
| `PRINTIVO_WORKER_MAX_GB` | largest clip | 60 |
| `PRINTIVO_MODELS` | models folder, same layout as in the app | as in the app |

The engine comes from `printivo_studio.engines.registry`. A new engine there works here without changes; add its model
file to the `Dockerfile` and to `Dockerfile.dockerignore`.

## Tested and not tested

Tested on Windows on 2026-12-23: the server and the app's client over localhost, with a test engine and with the real
RVM engine (DirectML), broken uploads, restart, cancel, time limit, wrong tokens.
Not tested: the Docker image, Linux, CUDA, a rented machine, a clip of several gigabytes.
