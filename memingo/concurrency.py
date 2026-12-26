"""Isolated tasks; no interpreter state is shared between workers."""
import queue
import threading
import time
import json
from concurrent.futures import ThreadPoolExecutor

def namespaces(project_directory):
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="memingo")
    slots = threading.BoundedSemaphore(16)
    def spawn(source):
        if not isinstance(source, str):
            raise ValueError("Task requires Memingo source text")
        if not slots.acquire(blocking=False):
            raise ValueError("Too many pending tasks")
        def run():
            from .interpreter import Interpreter
            from .parser import parse
            runtime = Interpreter(project_directory=project_directory)
            runtime.run(parse(source))
            return list(runtime.output)
        try:
            future = pool.submit(run)
        except BaseException:
            slots.release()
            raise
        future.add_done_callback(lambda _: slots.release())
        return {"wait": lambda timeout=None: future.result(timeout=timeout),
                "done": future.done, "cancel": future.cancel}
    def channel(capacity=16):
        if type(capacity) is not int or not 1 <= capacity <= 1024:
            raise ValueError("Channel capacity must be between 1 and 1024")
        messages = queue.Queue(capacity)
        def send(value, timeout=0):
            payload = json.dumps(value, allow_nan=False)
            if len(payload)>1024*1024:
                raise ValueError("Message exceeds size limit")
            try:
                messages.put(payload, timeout=timeout)
                return True
            except queue.Full:
                return False
        def receive(timeout=0):
            try:
                return {"ok":True,"value":json.loads(messages.get(timeout=timeout))}
            except queue.Empty:
                return {"ok":False,"value":None}
        return {"send":send,"receive":receive,"size":messages.qsize}
    def delay(seconds):
        if not 0 <= seconds <= 3600:
            raise ValueError("Invalid timer duration")
        return spawn("sleep(" + str(float(seconds)) + ")")
    return {"spawn":spawn,"channel":channel,"delay":delay,
            "monotonic":time.monotonic,
            "shutdown":lambda:pool.shutdown(wait=True,cancel_futures=True)}
