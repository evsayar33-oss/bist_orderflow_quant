import unittest
import pandas as pd
from short_history_research import advance
class Continuity(unittest.TestCase):
    def test_short_source_registers_without_cross_section(self):
        state={}; day=pd.Timestamp("2026-11-27")
        idx=pd.bdate_range(end=day,periods=7)
        hist={"NEW":pd.DataFrame({"close":range(100,107)},index=idx)}
        add=lambda ds,n:ds+pd.offsets.BDay(n)
        between=lambda a,b:pd.bdate_range(a,b)
        advance(state,["NEW","MISSING"],hist,day,add,between)
        assets=state["short_history_research"]["assets"]
        self.assertEqual(assets["NEW"]["rules"]["mom_5"]["pending"]["side"],1)
        self.assertIsNone(assets["NEW"]["rules"]["mom_252"]["pending"])
        self.assertEqual(assets["MISSING"]["status"],"WAITING_PRICE")
