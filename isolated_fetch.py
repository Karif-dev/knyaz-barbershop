"""Run each browser acquisition in a short-lived, bounded child process."""
import fcntl
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT=Path(__file__).resolve().parent
LOCK=Path(tempfile.gettempdir())/'knyaz-browser-acquisition.lock'
log=logging.getLogger(__name__)
MAX_RESULT=32*1024*1024
TIMEOUTS={'yclients':180,'reviews':210,'probe':45}

def _driver_directory():
    # Locate only Playwright's private runtime, without importing the browser
    # package in the long-lived web worker or touching a system Node executable.
    from importlib.util import find_spec
    spec = find_spec('playwright')
    if spec and spec.origin:
        return Path(spec.origin).parent / 'driver'


def _browser_cache_paths():
    driver = _driver_directory()
    if driver and not driver.is_symlink():
        if not os.environ.get('PLAYWRIGHT_NODEJS_PATH'):
            yield driver / 'node'
        # Playwright loads its JS bundles even when the browser is elsewhere.
        library = driver / 'package' / 'lib'
        if not (driver / 'package').is_symlink() and not library.is_symlink():
            yield from library.glob('*Bundle.js')

    configured = os.environ.get('PLAYWRIGHT_BROWSERS_PATH')
    if configured == '0':
        if not driver:
            return
        root = driver / 'package' / '.local-browsers'
    else:
        root = Path(configured) if configured else Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')/'ms-playwright'
    if root.is_symlink() or not root.is_dir():
        return
    for install in root.iterdir():
        if install.is_symlink() or not install.name.startswith(('chromium-', 'chromium_headless_shell-', 'ffmpeg-')):
            continue
        try:
            yield from install.rglob('*')
        except OSError:
            continue


def _release_browser_file_cache():
    """Hint only after the isolated child has exited, while still locked."""
    if sys.platform != 'linux' or not hasattr(os, 'posix_fadvise') or not hasattr(os, 'POSIX_FADV_DONTNEED'):
        return
    count = 0
    try:
        for path in _browser_cache_paths():
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size < 256 * 1024:
                    continue
                fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
                try:
                    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    count += 1
                finally:
                    os.close(fd)
            except OSError:
                continue
    except (OSError, ImportError, ValueError):
        pass  # Cache advice must never change the outcome of a sync.
    log.info('KNYAZ_CACHE advised_files=%s', count)


def run_fetch(kind):
    if kind not in TIMEOUTS:raise ValueError('Unknown acquisition')
    # One browser per container, including concurrent manual and scheduled jobs.
    # A busy acquisition may finish before a second one begins; no unbounded queue.
    with LOCK.open('a+b') as lock:
        deadline=time.monotonic()+15
        while True:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>=deadline:raise TimeoutError('Another browser sync is running')
                time.sleep(.2)
        with tempfile.TemporaryDirectory(prefix='knyaz-fetch-') as tmp:
            output=Path(tmp)/'result.json'
            # The fetcher does not publish or authenticate to our own service.
            env=dict(os.environ,DISABLE_BACKGROUND_SYNC='1',PYTHONUNBUFFERED='1')
            for key in ('ADMIN_PASSWORD','SECRET_KEY','GITHUB_TOKEN','GITHUB_REPO','GITHUB_BRANCH'):env.pop(key,None)
            proc=subprocess.Popen([sys.executable,str(ROOT/'isolated_fetch.py'),kind,str(output)],cwd=ROOT,env=env,start_new_session=True)
            started=time.monotonic()
            try:
                code=proc.wait(timeout=TIMEOUTS[kind])
                if code!=0 or not output.is_file() or output.stat().st_size>MAX_RESULT:
                    raise RuntimeError('Browser acquisition failed')
                with output.open(encoding='utf-8') as stream:result=json.load(stream)
                if result.get('error'):
                    if result['error']=='captcha':
                        from update_reviews import CaptchaError
                        raise CaptchaError('Yandex SmartCaptcha: defer until next daily attempt')
                    raise RuntimeError('Browser acquisition failed: '+str(result['error'])[:80])
                return result['data']
            finally:
                # The child has its own process group. Remove any remaining
                # Playwright driver/Chromium processes even after a normal exit.
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                if proc.poll() is None:proc.wait(timeout=10)
                try:_release_browser_file_cache()
                except OSError:pass
                log.info('KNYAZ_FETCH kind=%s pid=%s exit=%s duration=%.2fs',kind,proc.pid,proc.returncode,time.monotonic()-started)

def _main(kind,path):
    try:
        if kind=='yclients':
            from app import _fetch_yclients_services_local
            data=_fetch_yclients_services_local()
        elif kind=='reviews':
            from update_reviews import _fetch_playwright_local,ORG_URLS
            data=_fetch_playwright_local(ORG_URLS[0])
        elif kind=='probe':
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                try:
                    page=browser.new_page()
                    page.set_content('<html><title>knyaz-test</title><p>OK</p></html>')
                    data={'title':page.title(),'text':page.locator('p').inner_text()}
                finally:browser.close()
        else:raise ValueError('Unknown acquisition')
        result={'data':data}
    except Exception as exc:
        result={'error':'captcha' if type(exc).__name__=='CaptchaError' else type(exc).__name__}
    with Path(path).open('w',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False)

if __name__=='__main__':
    _main(sys.argv[1],sys.argv[2])
