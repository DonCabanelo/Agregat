"""Bounded subprocess I/O for untrusted CLI output."""

import threading
import subprocess
import time

OUTPUT_LIMIT = 2 * 1024 * 1024


def collect(process, prompt, cancelled, terminate, limit=OUTPUT_LIMIT):
    overflow = threading.Event()
    buffers = [bytearray(), bytearray()]

    def read(stream, buffer):
        try:
            with stream:
                for chunk in iter(lambda: stream.read(8192), b''):
                    if len(buffer) + len(chunk) > limit:
                        overflow.set()
                        break
                    buffer.extend(chunk)
        except (OSError, ValueError):
            overflow.set()

    def write():
        try:
            with process.stdin:
                process.stdin.write(prompt.encode('utf-8'))
        except (BrokenPipeError, OSError, ValueError):
            pass

    threads = [
        threading.Thread(target=read, args=(process.stdout, buffers[0]), daemon=True),
        threading.Thread(target=read, args=(process.stderr, buffers[1]), daemon=True),
        threading.Thread(target=write, daemon=True),
    ]
    for thread in threads:
        thread.start()
    while process.poll() is None:
        if cancelled.is_set() or overflow.is_set():
            terminate()
            break
        time.sleep(0.05)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        terminate()
        raise
    for thread in threads:
        thread.join(timeout=1)
    if overflow.is_set():
        raise ValueError('Вывод CLI превысил допустимый размер (2 МБ на поток).')
    if any(thread.is_alive() for thread in threads):
        raise ValueError('CLI оставил открытые потоки вывода.')
    return tuple(bytes(buffer).decode('utf-8', errors='replace') for buffer in buffers)
