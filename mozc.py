"""A single GTK-thread uim context. Never send preedit to the PTY."""
import ctypes as C

P, I, S = C.c_void_p, C.c_int, C.c_char_p
lib = C.CDLL("libuim.so.8")


def bind(name, result, *args):
    function = getattr(lib, "uim_" + name)
    function.restype = result
    function.argtypes = args
    return function


init = bind("init", I)
create = bind("create_context", P, P, S, S, S, P, P)
current = bind("get_current_im_name", S, P)
preedit = bind("set_preedit_cb", None, P, P, P, P)
selector = bind("set_candidate_selector_cb", None, P, P, P, P, P)
props = bind("set_prop_list_update_cb", None, P, P)
activate = bind("prop_activate", None, P, S)
focus = bind("focus_in_context", None, P)
reset = bind("reset_context", None, P)
press = bind("press_key", I, P, I, I)
release = bind("release_key", I, P, I, I)
candidate = bind("get_candidate", P, P, I, I)
value = bind("candidate_get_cand_str", S, P)
free = bind("candidate_free", None, P)
destroy = bind("release_context", None, P)
quit_uim = bind("quit", None)


class Mozc:
    def __init__(self, send):
        self.parts = []
        self.count = self.index = 0
        self.mode = None
        self.callbacks = []

        def callback(fn, *types):
            cb = C.CFUNCTYPE(None, P, *types)(lambda _, *args: fn(*args))
            self.callbacks.append(cb)
            return cb

        if init():
            raise RuntimeError("uim_init failed")
        self.ctx = create(None, b"UTF-8", b"ja", b"mozc", None, callback(send, S))
        if not self.ctx or current(self.ctx) != b"mozc":
            raise RuntimeError("uim-mozc is not available")
        preedit(self.ctx, callback(self.parts.clear),
                callback(lambda a, s: self.parts.append((a, s.decode())), I, S),
                callback(lambda: None))
        selector(self.ctx, callback(self._page, I, I),
                 callback(self._select, I), callback(self._shift, I),
                 callback(lambda: self._page(0, 0)))
        props(self.ctx, callback(self._properties, S))
        focus(self.ctx)
        self.direct()

    def _properties(self, data):
        for line in data.decode().splitlines():
            fields = line.split("\t")
            if fields[0] == "leaf" and len(fields) >= 7 and fields[-1] == "*":
                if fields[5].startswith("action_mozc_"):
                    self.mode = None if fields[5] == "action_mozc_direct" else fields[2]
                    return

    def _page(self, count, limit):
        self.count, self.limit, self.index = count, limit or 9, 0

    def _select(self, index):
        self.index = max(0, index)

    def _shift(self, direction):
        if self.count:
            self.index = (self.index + (1 if direction else -1) * self.limit) % self.count

    def choices(self):
        start = self.index // self.limit * self.limit
        for i in range(start, min(start + self.limit, self.count)):
            item = candidate(self.ctx, i, i - start)
            if item:
                try:
                    yield i == self.index, f"{i - start + 1} {(value(item) or b'').decode()}"
                finally:
                    free(item)

    def direct(self):
        # Switching to direct mode alone would submit the composition.
        reset(self.ctx)
        activate(self.ctx, b"action_mozc_direct")
        self.parts.clear()
        self._page(0, 0)
        self.mode = None

    def toggle(self):
        if self.mode is None:
            self.mode = "あ"
            activate(self.ctx, b"action_mozc_hiragana")
        else:
            self.direct()

    def key(self, code, modifiers=0):
        passed = press(self.ctx, code, modifiers)
        release(self.ctx, code, modifiers)
        return not passed

    def close(self):
        destroy(self.ctx)
        quit_uim()
        self.callbacks.clear()
