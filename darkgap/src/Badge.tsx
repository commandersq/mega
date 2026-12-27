import { BadgeCheck } from 'lucide-react';
export const bots = new Set(['darkknight_studiobot', 'gifbot', 'botfather']);
export const Badge = ({ user, verified }: { user?: string | null; verified?: boolean }) =>
  (verified || ['commander04', 'darkknight_studio', ...bots].includes(user?.toLowerCase() ?? '')) ? <BadgeCheck className="tick" size={18} aria-label="verified" /> : null;
