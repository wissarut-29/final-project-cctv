/* เส้นทางแบบ hash (#/…) เหมือนหน้าเว็บเดิม เพื่อให้ FastAPI เสิร์ฟไฟล์เดียวได้ และลิงก์ใน LINE (#/incidents/:id) ใช้ต่อได้ */
import { useEffect, useState } from "react";
import { useApp } from "./state";
import { Shell } from "./components/Shell";
import { PinDialog, Toasts, Loading } from "./components/ui";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";
import { Incidents } from "./pages/Incidents";
import { IncidentDetail } from "./pages/IncidentDetail";
import { Cameras } from "./pages/Cameras";
import { Summary } from "./pages/Summary";
import { Reports } from "./pages/Reports";
import { Health } from "./pages/Health";
import { Settings } from "./pages/settings/Settings";

const readHash = () => location.hash.replace(/^#\/?/, "");
export function useRoute() {
  const [r, setR] = useState(readHash());
  useEffect(() => { const on = () => { setR(readHash()); scrollTo(0, 0); }; addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  return r;
}

export function App() {
  const { me, booted, S } = useApp();
  const route = useRoute();
  const [p, arg] = route.split("/");
  if (!booted) return <Loading />;
  if (!me || p === "login") return <><Login /><Toasts /></>;
  if (!S) return <Loading />;
  let page;
  if (p === "incidents" && arg) page = <IncidentDetail id={+arg} />;
  else if (p === "incidents") page = <Incidents />;
  else if (p === "cameras") page = <Cameras />;
  else if (p === "summary") page = <Summary />;
  else if (p === "reports") page = <Reports />;
  else if (p === "health") page = <Health />;
  else if (p === "settings") page = <Settings tab={arg || "zones"} />;
  else page = <Dashboard />;
  return <><Shell route={route}>{page}</Shell><PinDialog /><Toasts /></>;
}
