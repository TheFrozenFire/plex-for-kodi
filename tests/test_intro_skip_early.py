# coding=utf-8
"""
Early Skip Intro button vs auto-skip.

Showing the manual button from the start stores an overridden intro start of 0.
That override must not drive auto-skip: seek-on-start and the timed skip follow
the marker's real start. Pressing the button still jumps to the intro end.
Credits are unaffected.

Importing the player window can start a monitor thread; abort first so it exits.
"""

from __future__ import absolute_import

import xbmcgui
from kodienv import ENV

ENV.abort_requested = True
from lib import util  # noqa: E402
from lib.windows import seekdialog  # noqa: E402

from .base import KodiTestCase  # noqa: E402


INTRO_END = 150000
CREDITS_START = 1200000
CREDITS_END = 1400000
DURATION = 1800000


class FakeAction(object):
    def __init__(self, action_id):
        self.action_id = action_id

    def __eq__(self, other):
        return self.action_id == other

    def getId(self):
        return self.action_id

    def getButtonCode(self):
        return 0


class FakePlayer(object):
    STATE_STOPPED = 0
    STATE_PLAYING = 1
    STATE_PAUSED = 2

    def __init__(self):
        self.playState = self.STATE_PAUSED


class FakeHandler(object):
    def __init__(self):
        self.player = FakePlayer()
        self.playlist = None
        self.creditMarkerHit = None


def marker_def(kind, start, end):
    marker = seekdialog.Marker({
        "startTimeOffset": start,
        "endTimeOffset": end,
        "type": kind,
        "final": False,
    })
    definition = seekdialog.MARKERS[kind].copy()
    definition["marker"] = marker
    definition["marker_type"] = kind
    return definition


def dialog(markers, offset=0, early=True, auto_intro=True, auto_credits=False, binge=False):
    """A SeekDialog with no Kodi window, enough state for marker display."""
    screen = seekdialog.SeekDialog.__new__(seekdialog.SeekDialog)
    screen.handler = FakeHandler()
    screen._props = {}
    screen.setProperty = lambda key, value: screen._props.__setitem__(key, value)
    screen.getProperty = lambda key: screen._props.get(key, "")
    screen.getBoolProperty = lambda key: screen._props.get(key, "") == "1"
    screen.seeks = []
    screen.doSeek = lambda target=None, **kwargs: screen.seeks.append(target)
    screen.resetAutoSeekTimer = lambda *args, **kwargs: None
    screen.setFocusId = lambda focus_id: None
    screen.hideOSD = lambda **kwargs: None
    screen.osdVisible = lambda: False
    screen.getFocusId = lambda: seekdialog.SeekDialog.SKIP_MARKER_BUTTON_ID
    screen.trueOffset = lambda: screen.offset

    screen._hideDelay = 4
    screen._duration = DURATION
    screen.offset = offset
    screen.isDirectPlay = True
    screen.baseOffset = 0
    screen._enableMarkerSkip = True
    screen.markers = markers
    screen._currentMarker = None
    screen._introSkipShownStarted = None
    screen._creditsSkipShownStarted = None
    screen.countingDownMarker = False
    screen._navigatedViaMarkerOrChapter = False
    screen._ignoreInput = False
    screen._applyingSeek = False
    screen._lastAction = None
    screen._playerDebugActive = False
    screen._playerNativePPIActive = False
    screen.lastFocusID = 0
    screen.showSkipIntro = True
    screen.showSkipCredits = True
    screen.showIntroSkipEarly = early
    screen.autoSkipIntro = auto_intro
    screen.autoSkipCredits = auto_credits
    screen.bingeMode = binge
    screen.skipIntroButtonTimeout = 10
    screen.skipCreditsButtonTimeout = 10
    return screen


def countdown_for(start, offset):
    threshold = start + util.addonSettings.autoSkipOffset * 1000
    return int(max(
        round((threshold - offset) / 1000.0) + 1,
        min(util.addonSettings.autoSkipOffset, int((DURATION - offset) / 1000.0))
    ))


class IntroSkipEarlyTest(KodiTestCase):
    def test_early_button_does_not_seek_on_start_past_a_later_intro(self):
        intro = marker_def("intro", 90000, INTRO_END)
        screen = dialog([intro], offset=0)

        skipped_to = screen.displayMarkers(onlyReturnIntroMD=True, offset=0, setSkipped=True)

        self.assertFalse(skipped_to)
        self.assertFalse(intro["markerAutoSkipped"])
        # the override still exists so the manual button can show from 0:00
        self.assertEqual(0, intro["overrideStartOff"])
        self.assertEqual([], screen.seeks)

    def test_seek_on_start_uses_the_real_start_threshold(self):
        near = marker_def("intro", 2000, INTRO_END)
        screen = dialog([near])
        skipped_to = screen.displayMarkers(onlyReturnIntroMD=True, offset=0, setSkipped=True)
        self.assertEqual(INTRO_END + seekdialog.MARKER_END_JUMP_OFF, skipped_to)
        self.assertTrue(near["markerAutoSkipped"])

        just_after = marker_def("intro", 2001, INTRO_END)
        screen = dialog([just_after])
        skipped_to = screen.displayMarkers(onlyReturnIntroMD=True, offset=0, setSkipped=True)
        self.assertFalse(skipped_to)
        self.assertFalse(just_after["markerAutoSkipped"])

        at_zero = marker_def("intro", 0, 60000)
        screen = dialog([at_zero], early=False)
        skipped_to = screen.displayMarkers(onlyReturnIntroMD=True, offset=None, setSkipped=True)
        self.assertEqual(60000 + seekdialog.MARKER_END_JUMP_OFF, skipped_to)

    def test_timed_auto_skip_waits_until_the_real_intro_start(self):
        intro = marker_def("intro", 90000, INTRO_END)
        screen = dialog([intro], offset=0)
        screen.handler.player.playState = FakePlayer.STATE_PLAYING

        screen.displayMarkers(offset=0)

        self.assertEqual([], screen.seeks)
        # the first playing tick stores the countdown after decrementing it once
        self.assertEqual(countdown_for(90000, 0) - 1, intro["countdown_initial"])
        self.assertGreater(intro["countdown_initial"], 60)
        self.assertEqual("1", screen.getProperty("show.markerSkip"))

        guard = intro["countdown_initial"] + 5
        for _ in range(guard):
            if screen.seeks:
                break
            screen.displayMarkers(offset=0)

        self.assertEqual([INTRO_END + seekdialog.MARKER_END_JUMP_OFF], screen.seeks)
        # the countdown was armed from the real start, so it cannot fire immediately
        self.assertGreater(intro["countdown_initial"], 1)

    def test_manual_skip_still_jumps_to_the_intro_end(self):
        intro = marker_def("intro", 90000, INTRO_END)
        screen = dialog([intro], offset=0)

        screen.displayMarkers(offset=0)
        self.assertEqual([], screen.seeks)
        self.assertIs(intro, screen._currentMarker)

        screen.onAction(FakeAction(xbmcgui.ACTION_SELECT_ITEM))

        self.assertEqual([INTRO_END + seekdialog.MARKER_END_JUMP_OFF], screen.seeks)
        self.assertTrue(intro["skipped"])

    def test_button_stays_hidden_at_zero_without_the_early_option(self):
        intro = marker_def("intro", 90000, INTRO_END)
        screen = dialog([intro], offset=0, early=False, auto_intro=True)

        found = screen.getCurrentMarkerDef(offset=0)
        skipped_to = screen.displayMarkers(onlyReturnIntroMD=True, offset=0, setSkipped=True)

        self.assertIsNone(found)
        self.assertIsNone(intro["overrideStartOff"])
        self.assertFalse(skipped_to)

    def test_early_button_ignores_intros_past_the_window(self):
        window = util.addonSettings.skipIntroButtonShowEarlyThreshold2 * 1000
        inside = marker_def("intro", window, window + 60000)
        screen = dialog([inside], offset=0, auto_intro=False)
        self.assertIs(inside, screen.getCurrentMarkerDef(offset=0))

        outside = marker_def("intro", window + 1, window + 60000)
        screen = dialog([outside], offset=0, auto_intro=False)
        self.assertIsNone(screen.getCurrentMarkerDef(offset=0))

    def test_auto_skip_off_shows_the_button_and_does_not_seek(self):
        intro = marker_def("intro", 90000, INTRO_END)
        screen = dialog([intro], offset=0, auto_intro=False)

        screen.displayMarkers(offset=0)

        self.assertEqual([], screen.seeks)
        self.assertEqual("1", screen.getProperty("show.markerSkip"))
        self.assertIs(intro, screen._currentMarker)

    def test_credits_auto_skip_still_uses_the_credits_marker(self):
        intro = marker_def("intro", 90000, INTRO_END)
        credits = marker_def("credits", CREDITS_START, CREDITS_END)
        screen = dialog([intro, credits], offset=0, early=True, auto_intro=True, auto_credits=True)

        # at the beginning the early intro button is current; credits are not sought
        self.assertFalse(screen.displayMarkers(onlyReturnIntroMD=True, offset=0, setSkipped=True))
        self.assertIs(intro, screen.getCurrentMarkerDef(offset=0))
        self.assertIsNone(credits["overrideStartOff"])

        screen.offset = CREDITS_START
        screen.handler.player.playState = FakePlayer.STATE_PAUSED
        screen.displayMarkers(offset=CREDITS_START)

        self.assertEqual([], screen.seeks)
        self.assertIs(credits, screen._currentMarker)
        self.assertEqual(countdown_for(CREDITS_START, CREDITS_START), credits["countdown_initial"])
        self.assertLess(credits["countdown_initial"], 10)

        credits["countdown"] = 0
        screen.displayMarkers(offset=CREDITS_START)

        self.assertEqual([CREDITS_END + seekdialog.MARKER_END_JUMP_OFF], screen.seeks)
