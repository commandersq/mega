import { BadgeCheck } from 'lucide-react';
export const bots = new Set(['darkknight_studiobot']);
export const Badge = ({ user }: { user?: string | null }) =>
  ['commander04', 'darkknight_studio', ...bots].includes(user?.toLowerCase() ?? '') ? <BadgeCheck className="tick" size={18} aria-label="verified" /> : null;
