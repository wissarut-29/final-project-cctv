/* โหลดข้อมูลของหน้า แล้วโหลดใหม่เมื่อมีเหตุการณ์สด (dataVer) หรือ deps เปลี่ยน · เก็บข้อมูลเดิมไว้ระหว่างโหลดใหม่ ไม่กระพริบ */
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "../state";

export function useData<T>(loader: () => Promise<T>, deps: unknown[] = [], live = true) {
  const { dataVer, showErr } = useApp();
  const [data, setData] = useState<T | null>(null);
  const seq = useRef(0);
  const reload = useCallback(async () => {
    const n = ++seq.current;
    try { const d = await loader(); if (n === seq.current) setData(d); }
    catch (e: any) { if (e?.status !== 401) showErr(e); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { reload(); }, [reload, live ? dataVer : 0]);
  return [data, reload, setData] as const;
}
