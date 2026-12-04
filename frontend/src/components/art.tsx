/* ภาพอุปกรณ์วาดเองเป็น SVG (ไม่ติดลิขสิทธิ์) · ไฟขยับตามสถานะจริงจากระบบ
   ไซเรน 12V ติดผนัง · ตู้ควบคุม NANO-102W กับไฟสถานะ 4 ดวง (ไฟเลี้ยง / Wi-Fi / MQTT / ไซเรนทำงาน) · กล้องติดผนัง */

export function SirenArt({ on = false, pending = false, size = 120 }: { on?: boolean; pending?: boolean; size?: number }) {
  const lamp = on ? "#FF4D4D" : pending ? "#F4B740" : "#E9EBEE";
  return (
    <svg viewBox="0 0 160 160" width={size} height={size} role="img" aria-label={on ? "ไซเรนกำลังดัง" : "ไซเรนภายนอก"}>
      <defs>
        <radialGradient id="sr-g" cx="50%" cy="40%" r="60%"><stop offset="0" stopColor="#fff" stopOpacity=".9" /><stop offset="1" stopColor={lamp} /></radialGradient>
        <linearGradient id="sr-b" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FBFBFC" /><stop offset="1" stopColor="#D9DCE1" /></linearGradient>
      </defs>
      <ellipse cx="80" cy="146" rx="46" ry="7" fill="#000" opacity=".12" />
      <rect x="30" y="44" width="100" height="96" rx="18" fill="url(#sr-b)" stroke="#C9CDD3" />
      {Array.from({ length: 5 }, (_, i) => <rect key={i} x="46" y={86 + i * 9} width="68" height="4" rx="2" fill="#C3C7CE" />)}
      <path d="M44 48 Q80 2 116 48 Z" fill="url(#sr-g)" stroke={on ? "#E03A3A" : "#C9CDD3"} className={on ? "blink" : ""} />
      {on && <g stroke="#FF4D4D" strokeWidth="5" strokeLinecap="round" className="blink"><path d="M18 30 L30 38" /><path d="M142 30 L130 38" /><path d="M80 0 L80 10" /></g>}
      <circle cx="80" cy="66" r="4" fill={on ? "#FF4D4D" : "#9AA0A8"} />
    </svg>
  );
}

export function ControlBoxArt({ power = true, wifi = true, mqtt = true, siren = false, size = 120 }: { power?: boolean; wifi?: boolean; mqtt?: boolean; siren?: boolean; size?: number }) {
  const leds: [boolean, string, boolean][] = [[power, "#3DBE83", false], [wifi, "#3DBE83", false], [mqtt, "#3DBE83", false], [siren, "#FF4D4D", true]];
  return (
    <svg viewBox="0 0 160 160" width={size} height={size} role="img" aria-label="ตู้ควบคุมกันน้ำพร้อมไฟสถานะ 4 ดวง">
      <defs><linearGradient id="cb-b" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#FFFFFF" /><stop offset="1" stopColor="#DADDE2" /></linearGradient></defs>
      <ellipse cx="80" cy="150" rx="52" ry="6" fill="#000" opacity=".12" />
      <path d="M26 24 L134 24 L140 34 L20 34 Z" fill="#E3E6EA" stroke="#C9CDD3" />
      <rect x="24" y="34" width="112" height="110" rx="12" fill="url(#cb-b)" stroke="#C9CDD3" />
      <rect x="34" y="44" width="92" height="90" rx="8" fill="none" stroke="#D3D7DC" />
      {leds.map(([on, c, blink], i) => (
        <g key={i}><circle cx={52 + i * 19} cy="64" r="6.5" fill={on ? c : "#C6CAD0"} className={on && blink ? "blink" : ""} />{on && <circle cx={52 + i * 19} cy="64" r="11" fill={c} opacity=".18" />}</g>
      ))}
      <rect x="60" y="94" width="40" height="8" rx="4" fill="#C9CDD3" />
      <rect x="72" y="144" width="7" height="12" rx="2" fill="#9AA0A8" /><rect x="84" y="144" width="7" height="12" rx="2" fill="#9AA0A8" />
    </svg>
  );
}

export function CameraArt({ online = true, led = false, size = 120 }: { online?: boolean; led?: boolean; size?: number }) {
  return (
    <svg viewBox="0 0 160 160" width={size} height={size} role="img" aria-label="กล้องวงจรปิดติดผนัง">
      <defs><linearGradient id="cm-b" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FFFFFF" /><stop offset="1" stopColor="#D7DADF" /></linearGradient></defs>
      <rect x="112" y="40" width="20" height="70" rx="6" fill="#E3E6EA" stroke="#C9CDD3" />
      <path d="M118 76 L96 88" stroke="#C9CDD3" strokeWidth="10" strokeLinecap="round" />
      <rect x="22" y="58" width="86" height="56" rx="24" fill="url(#cm-b)" stroke="#C9CDD3" />
      <circle cx="46" cy="86" r="17" fill="#1C2026" /><circle cx="46" cy="86" r="9" fill="#2E3540" /><circle cx="42" cy="82" r="3" fill="#7C8796" />
      {led && <><circle cx="74" cy="76" r="6" fill="#FFE8A3" /><circle cx="74" cy="76" r="14" fill="#FFE8A3" opacity=".35" /></>}
      <circle cx="92" cy="76" r="3.5" fill={online ? "#3DBE83" : "#C42B2B"} />
      <path d="M28 54 L20 40 M60 50 L62 34" stroke="#C9CDD3" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}
