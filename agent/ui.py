"""Pluggable I/O so the same pipeline runs from the terminal or the web dashboard."""


class CLI:
    def say(self, msg):
        print(msg)

    def stage(self, title):
        print(f"\n=== {title} ===")

    def ask(self, prompt, kind="text"):
        if kind == "approve":
            return input("Send this? [y/N] ")
        print(f"\n{prompt}")
        return input("> ")


current = CLI()


def set_ui(obj):
    global current
    current = obj


def say(msg):
    current.say(msg)


def stage(title):
    current.stage(title)


def ask(prompt, kind="text"):
    return current.ask(prompt, kind)
