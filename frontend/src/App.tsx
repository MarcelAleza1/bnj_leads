import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import LayoutShell from "@/components/LayoutShell";
import FundingPage from "@/pages/FundingPage";
import OutreachPage from "@/pages/OutreachPage";
import PersonsPage from "@/pages/PersonsPage";

export default function App() {
  return (
    <BrowserRouter>
      <LayoutShell>
        <Routes>
          <Route path="/" element={<Navigate to="/outreach" replace />} />
          <Route path="/outreach" element={<OutreachPage />} />
          <Route path="/persons" element={<PersonsPage />} />
          <Route path="/funding" element={<FundingPage />} />
        </Routes>
      </LayoutShell>
    </BrowserRouter>
  );
}
