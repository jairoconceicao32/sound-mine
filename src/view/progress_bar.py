import wx

from src.view.screen import NoFocusPanel

BAR_HEIGHT = 18


class ProgressBar(NoFocusPanel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent, size=(-1, BAR_HEIGHT))
        self._fraction = 0.0
        self.SetMinSize((-1, BAR_HEIGHT))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, lambda event: (self.Refresh(), event.Skip()))

    @property
    def fraction(self) -> float:
        return self._fraction

    def set_fraction(self, fraction: float) -> None:
        fraction = min(max(fraction, 0.0), 1.0)
        if int(fraction * 1000) == int(self._fraction * 1000):
            return
        self._fraction = fraction
        self.Refresh()

    def _on_paint(self, event: wx.PaintEvent) -> None:
        dc = wx.AutoBufferedPaintDC(self)
        width, height = self.GetClientSize()
        dc.SetBackground(wx.Brush(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)))
        dc.Clear()
        dc.SetPen(wx.Pen(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)))
        dc.SetBrush(wx.TRANSPARENT_BRUSH)
        dc.DrawRectangle(0, 0, width, height)
        filled = int((width - 2) * self._fraction)
        if filled > 0:
            colour = wx.SystemSettings.GetColour(wx.SYS_COLOUR_HIGHLIGHT)
            dc.SetPen(wx.Pen(colour))
            dc.SetBrush(wx.Brush(colour))
            dc.DrawRectangle(1, 1, filled, height - 2)
