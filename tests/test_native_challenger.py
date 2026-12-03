import unittest
import pandas as pd
import native_challenger as c

class NativeChallenger(unittest.TestCase):
    def test_calendar_exact_and_missing_not_zero(self):
        day=pd.Timestamp("2026-01-30")
        ix=pd.bdate_range(end=day,periods=12)
        g=pd.DataFrame({"close":range(100,112)},index=ix)
        state={"portfolio":"unchanged"}
        add=lambda ds,n:ds+pd.offsets.BDay(n)
        between=lambda a,b:pd.bdate_range(a,b)
        o=c.advance(state,["NEW","MISSING"],{"NEW":g},day,add,between)
        self.assertEqual(o["registered_assets"],2)
        self.assertEqual(o["pending_cohorts"],3)
        self.assertEqual(o["exact_marks"],0)
        self.assertEqual(state["portfolio"],"unchanged")
        nxt=add(day,6);f=pd.DataFrame({"close":range(100,118)},index=pd.bdate_range(end=nxt,periods=18))
        o=c.advance(state,["NEW"],{"NEW":f},nxt,add,between)
        self.assertGreater(o["exact_marks"],0)
        self.assertFalse(o["live_allowed"])
        count=o["exact_marks"]
        o=c.advance(state,["NEW"],{"NEW":f},nxt,add,between)
        self.assertEqual(o["exact_marks"],count)
