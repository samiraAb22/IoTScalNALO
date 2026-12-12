#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - starting, stopping and cleaning an Eclipse ACME CSE.

The campaign protocol says that after each run the CSEs and the Local
Collaboration Managers are stopped and their data cleaned, so that one run does
not influence the next one. For a real ACME that means restarting it with an
empty database before every run.

This module is adapted from the `Acme` class of the reference implementation of
IoTScal-CoM, including the two things that are easy to get wrong: the entry
point changed across ACME versions, and an ACME killed while writing leaves a
truncated TinyDB file that `--db-reset` cannot read, so the data directory is
purged before each start.

    python3 -m nalo.acme_ctl --acme-dir ~/ACME-oneM2M-CSE \\
            --cse-url http://127.0.0.1:7579/cse-in --config acme.ini start
"""

from __future__ import annotations

import argparse
import os
import shlex
import signal
import socket
import subprocess
import sys
import time
from typing import List, Optional
from urllib.parse import urlparse

import requests


def detect_entry(acme_dir: str) -> str:
    """ACME is `acme.py`, then `python -m acme`, then `python -m acmecse`."""
    if os.path.exists(os.path.join(acme_dir, "acme.py")):
        return "acme.py"
    if os.path.exists(os.path.join(acme_dir, "acme", "__main__.py")):
        return "-m acme"
    return "-m acmecse"


def cse_responds(cse_url: str, fast: bool = False, timeout: float = 2.0) -> bool:
    try:
        t = time.monotonic()
        r = requests.get(cse_url, timeout=timeout, headers={
            "Accept": "application/json", "X-M2M-Origin": "CAdmin",
            "X-M2M-RI": "probe", "X-M2M-RVI": "3"})
        return r.status_code < 500 and (not fast or time.monotonic() - t < 0.2)
    except requests.exceptions.RequestException:
        return False


def wait_cse(cse_url: str, max_wait: float = 180) -> bool:
    """Wait until the CSE answers quickly three times in a row: its queue is empty."""
    end, good = time.time() + max_wait, 0
    while good < 3:
        if time.time() > end:
            return False
        good = good + 1 if cse_responds(cse_url, fast=True) else 0
        time.sleep(0.5)
    return True


class Acme:
    """One ACME instance, started and cleaned by the campaign."""

    def __init__(self, acme_dir: str, cse_url: str, config: Optional[str] = None,
                 cmd: Optional[str] = None, log_path: str = "acme.log",
                 data_dir: Optional[str] = None):
        self.dir, self.cse_url, self.proc = acme_dir, cse_url, None
        self.config = config
        if cmd is None:
            cmd = os.environ.get("ACME_CMD")
        if cmd is None:
            entry = detect_entry(acme_dir)
            cmd = f"{shlex.quote(sys.executable)} {entry} --headless --db-reset"
            if config:
                cmd += f" --config {shlex.quote(os.path.abspath(config))}"
        self.cmd = cmd
        self.log_path = os.path.abspath(log_path)
        self.data_dir = data_dir

    # ------------------------------------------------------------------ ports
    def _hostport(self):
        u = urlparse(self.cse_url)
        return u.hostname or "127.0.0.1", u.port or 80

    def _port_busy(self) -> bool:
        host, port = self._hostport()
        with socket.socket() as s:
            s.settimeout(1)
            return s.connect_ex((host, port)) == 0

    def _wait_port_free(self, timeout: float = 60) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if not self._port_busy():
                return True
            time.sleep(1)
        return False

    # ------------------------------------------------------------- lifecycle
    def _purge_db(self) -> None:
        for ddir in [self.data_dir, os.path.join(self.dir, "data")]:
            if ddir and os.path.isdir(ddir):
                for f in os.listdir(ddir):
                    if f.endswith(".json"):
                        try:
                            os.remove(os.path.join(ddir, f))
                        except OSError:
                            pass

    def _start_once(self) -> Optional[str]:
        self._purge_db()
        logf = open(self.log_path, "a")
        self.proc = subprocess.Popen(shlex.split(self.cmd), cwd=self.dir, stdout=logf,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True)
        end = time.time() + 120
        while time.time() < end:
            if self.proc.poll() is not None:
                return f"ACME stopped while starting (see {self.log_path}); command: {self.cmd}"
            if cse_responds(self.cse_url):
                return None
            time.sleep(0.5)
        return f"ACME does not answer on {self.cse_url} (see {self.log_path})"

    def start(self, attempts: int = 4) -> None:
        err = None
        for k in range(attempts):
            if self._port_busy() and not self._wait_port_free(60):
                err = f"the port of {self.cse_url} is still busy (an older ACME?)"
            else:
                err = self._start_once()
                if err is None:
                    return
            print(f"   starting ACME: attempt {k + 1}/{attempts} failed ({err}); retry in 10 s")
            self.stop()
            time.sleep(10)
        raise SystemExit(err)

    def stop(self) -> None:
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(15)
            except Exception:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(15)
                except Exception:
                    pass
        self.proc = None
        self._wait_port_free(60)

    def restart(self) -> None:
        self.stop()
        time.sleep(1)
        self.start()

    def pid(self) -> Optional[int]:
        proc = self.proc
        try:
            return proc.pid if proc is not None and proc.poll() is None else None
        except Exception:
            return None


class AcmeFarm:
    """The N instances of one campaign, restarted together before each run."""

    def __init__(self, acme_dir: str, cse_urls: List[str], configs: Optional[List[str]] = None,
                 log_dir: str = "logs"):
        os.makedirs(log_dir, exist_ok=True)
        self.nodes = []
        for i, url in enumerate(cse_urls):
            cfg = configs[i] if configs and i < len(configs) else None
            self.nodes.append(Acme(acme_dir, url, config=cfg,
                                   log_path=os.path.join(log_dir, f"acme_{i + 1}.log")))

    def start(self) -> None:
        for i, node in enumerate(self.nodes):
            node.start()
            if i == 0:
                time.sleep(5)      # the IN-CSE must be up before the MN-CSEs register

    def restart(self) -> None:
        for node in self.nodes:
            node.stop()
        time.sleep(1)
        self.start()
        for node in self.nodes:
            wait_cse(node.cse_url)

    def stop(self) -> None:
        for node in self.nodes:
            node.stop()


def main() -> None:
    ap = argparse.ArgumentParser(description="start, stop or probe an ACME CSE")
    ap.add_argument("action", choices=["start", "stop", "restart", "probe", "entry"])
    ap.add_argument("--acme-dir", default=os.environ.get("ACME_DIR", ""))
    ap.add_argument("--cse-url", default="http://127.0.0.1:7579/cse-in")
    ap.add_argument("--config", default=None)
    ap.add_argument("--log", default="acme.log")
    a = ap.parse_args()

    if a.action == "entry":
        print(detect_entry(a.acme_dir))
        return
    if a.action == "probe":
        print("ok" if cse_responds(a.cse_url) else "no answer")
        return
    acme = Acme(a.acme_dir, a.cse_url, config=a.config, log_path=a.log)
    if a.action in ("start", "restart"):
        acme.start()
        print(f"ACME up on {a.cse_url} ({acme.cmd})")
    else:
        acme.stop()
        print("ACME stopped")


if __name__ == "__main__":
    main()
