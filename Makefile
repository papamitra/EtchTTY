PREFIX ?= $(HOME)/.local
APP = $(PREFIX)/lib/etchtty

.PHONY: install test
install:
	install -Dm755 etchtty.py "$(APP)/etchtty"
	install -m644 mozc.py "$(APP)/mozc.py"
	install -d "$(PREFIX)/bin" "$(PREFIX)/share/applications"
	ln -sfn "$(APP)/etchtty" "$(PREFIX)/bin/etchtty"
	sed 's|@EXEC@|$(APP)/etchtty|' etchtty.desktop.in > "$(PREFIX)/share/applications/etchtty.desktop"

test:
	/usr/bin/python3 smoke.py
