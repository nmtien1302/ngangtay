"""Stand-ins for the person in the older tests, which are about waiting, lists and the hard locks."""

from ngangtay.execution.program import Engine


class Ordinary(Engine):
    """The person says yes at once to presses that nothing is known against. The others go through the real gate."""

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.questions = []

    def _permitted(self, ask):
        if ask.final:
            return super()._permitted(ask)
        self.questions.append((ask.tier, ask.name))
        return True


class Agreed(Engine):
    """The person says yes to every question at once. A yes to sending still counts for the whole session."""

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.questions = []

    def _permitted(self, ask):
        if not super()._permitted(ask):
            self.questions.append((ask.tier, ask.name))
            self.grant(ask)
            return super()._permitted(ask)
        return True
