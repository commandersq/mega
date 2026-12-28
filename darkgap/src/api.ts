import { tr } from './i18n';
import { io } from 'socket.io-client';
export const socket = io({ autoConnect: false, reconnection: true, reconnectionAttempts: Infinity, reconnectionDelay: 500, reconnectionDelayMax: 5000, timeout: 10000, auth: cb => cb({ token: localStorage.getItem('dg') }) });
export const call = <T = any>(name: string, args: object = {}, timeout = 30000) => new Promise<T>((res, rej) =>
  socket.timeout(timeout).emit(name, args, (err: Error | null, r: { data: T; error?: string }) =>
    err ? rej(new Error(tr('پاسخی از سرور نرسید'))) : r.error ? rej(new Error(r.error)) : res(r.data)));
