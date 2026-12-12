"""Контролируемые потоки и listener для проверок, без OS hooks."""

import itertools
import queue
import threading

from keyboard import _generic as generic


class FakeAsyncKeyState:
    """Per-key LSB: нажатие ставит бит, опрос конкретного VK очищает его."""

    def __init__(self):
        self.pressed = set()
        self.queries = []
        self.error = None

    def press(self, vk):
        self.pressed.add(vk)

    def clear(self):
        self.pressed.clear()
        self.error = None

    def __call__(self, vk):
        self.queries.append(vk)
        if self.error is not None:
            raise self.error
        if vk in self.pressed:
            self.pressed.discard(vk)
            return 1
        return 0


class FakeThread:
    _ids = itertools.count(1000)

    def __init__(self, target=None, alive=True):
        self.target = target
        self.daemon = False
        self._alive = alive
        self.ident = next(self._ids)
        self.native_id = self.ident + 10000
        self.started = 0
        self.stop_calls = 0
        self.join_calls = []
        self.join_action = "stop"
        self.stop_error = None

    def start(self):
        self.started += 1
        self._alive = True

    def stop(self):
        self.stop_calls += 1
        if self.stop_error is not None:
            raise self.stop_error
        self._alive = False

    def join(self, timeout=None):
        self.join_calls.append(timeout)
        if self.stop_error is not None:
            raise self.stop_error
        if (self.join_action == "stop"
                or self.join_action == "stop_on_second" and len(self.join_calls) >= 2):
            self._alive = False

    def is_alive(self):
        return self._alive


class FakeGenericListener:
    start_if_necessary = generic.GenericListener.start_if_necessary

    def __init__(self, listening=True, with_threads=True):
        self.lock = threading.Lock()
        self.listening = listening
        self.queue = queue.Queue()
        self.handlers = []
        self.listening_thread = FakeThread(target=self.listen) if with_threads else None
        self.processing_thread = FakeThread(target=self.process) if with_threads else None

    def init(self):
        pass

    def listen(self):
        pass

    def process(self):
        pass


def install_thread_factory(monkeypatch):
    made = []

    def factory(target):
        thread = FakeThread(target=target, alive=False)
        made.append(thread)
        return thread

    monkeypatch.setattr(generic, "Thread", factory)
    return made


def live_pair(listener):
    return {
        "listening_alive": bool(listener.listening_thread
                                and listener.listening_thread.is_alive()),
        "processing_alive": bool(listener.processing_thread
                                 and listener.processing_thread.is_alive()),
        "listening_id": id(listener.listening_thread) if listener.listening_thread else None,
        "processing_id": id(listener.processing_thread) if listener.processing_thread else None,
    }
