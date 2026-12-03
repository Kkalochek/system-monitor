from concurrent.futures import ThreadPoolExecutor


class BackgroundJob:
    """Runs one operation at a time and delivers its result on the Tk thread."""

    def __init__(self, owner, name: str):
        self.owner = owner
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=name)
        self.future = None
        self.timer = None

    @property
    def busy(self) -> bool:
        return self.future is not None

    def start(self, operation, success, failure):
        if self.busy:
            raise RuntimeError("Дождитесь завершения текущей операции.")
        self.future = self.executor.submit(operation)
        self.poll(success, failure)

    def poll(self, success, failure):
        self.timer = None
        if not self.future.done():
            self.timer = self.owner.after(50, self.poll, success, failure)
            return
        future, self.future = self.future, None
        try:
            result = future.result()
        except Exception as error:
            failure(error)
        else:
            success(result)

    def close(self):
        if self.timer is not None:
            self.owner.after_cancel(self.timer)
        self.executor.shutdown(wait=False, cancel_futures=True)
