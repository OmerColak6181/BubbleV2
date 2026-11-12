import { MonitorSmartphone } from 'lucide-react';

export default function DesktopNotice() {
  return (
    <div className="sketch-sm mb-4 flex items-start gap-3 bg-[#fff4d6] p-3 text-sm font-bold text-ink/80 lg:hidden">
      <MonitorSmartphone size={22} className="mt-0.5 shrink-0 text-accent" />
      <p>Bu uygulama fiziksel klavyeyle çalışmak üzere tasarlandı. Masaüstü veya tablet + harici klavyeyle tam performans alırsın; telefonda ekran klavyesi oyunu yavaşlatabilir.</p>
    </div>
  );
}
