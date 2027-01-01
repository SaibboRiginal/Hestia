import { LitElement, css, html, nothing, svg } from 'lit';
import type { ReactiveController, ReactiveControllerHost } from 'lit';
import type { HestiaHost } from '../types';
import { kitStyles, toneColor, tokens } from '../styles';
import { tr } from '../i18n';

/** Small inline icon set (stroke icons, same style as the WebUI hx-icon). */
const ICONS: Record<string, string> = {
  // Same names and paths as the WebUI hx-icon set (checked by tools/governance/check_icons.py).
  chat: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z',
  bell: 'M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16zM10 20a2 2 0 0 0 4 0',
  'bell-off': 'M6 16V11a6 6 0 0 1 .6-2.6M9 5.6A6 6 0 0 1 18 11v5l1.5 2H6M10 20a2 2 0 0 0 4 0M3 3l18 18',
  calendar: 'M8 3v4M16 3v4M3.5 9.5h17M5 5h14a1.5 1.5 0 0 1 1.5 1.5v12A1.5 1.5 0 0 1 19 20H5a1.5 1.5 0 0 1-1.5-1.5v-12A1.5 1.5 0 0 1 5 5z',
  terminal: 'M4 17l5-5-5-5M12 19h8',
  file: 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  calculator: 'M6 2h12a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM8 6h8v4H8zM8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01',
  x: 'M18 6 6 18M6 6l12 12',
  check: 'M20 6 9 17l-5-5',
  'chevron-left': 'M15 18l-6-6 6-6',
  'chevron-right': 'M9 18l6-6-6-6',
  'chevron-down': 'M6 9l6 6 6-6',
  'chevron-up': 'M18 15l-6-6-6 6',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.3-4.3',
  archive: 'M3.5 4h17a.5.5 0 0 1 .5.5v4a.5.5 0 0 1-.5.5h-17a.5.5 0 0 1-.5-.5v-4a.5.5 0 0 1 .5-.5zM5 9v11h14V9M10 13h4',
  'mail-open': 'M3 10l9-6 9 6v10H3zM3 10l9 6 9-6',
  pushpin: 'M9 3h6l-1 6 4 4H6l4-4zM12 13v8',
  expand: 'M9 4H4v5M15 20h5v-5M4 4l6 6M20 20l-6-6',
  trash: 'M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6',
  edit: 'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
  play: 'M6 4l14 8-14 8z',
  pause: 'M7 4h3v16H7zM14 4h3v16h-3z',
  skip: 'M5 4l10 8-10 8zM19 5v14',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  menu: 'M3 6h18M3 12h18M3 18h18',
  sidebar: 'M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM9 4v16',
  'sidebar-right': 'M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM15 4v16',
  image: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM3.5 17l4.5-5 4 4 3-3 5.5 5M15.5 8.5h.01',
  keyboard: 'M4 6h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1zM7 10h.01M10.5 10h.01M14 10h.01M17 10h.01M8 14h8',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  send: 'M12 19V5M5 12l7-7 7 7',
  stop: 'M7 7h10v10H7z',
  paperclip: 'M21.4 11.1l-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5',
  'thumb-up': 'M7 10v11H4V10zM7 10l4-8a2 2 0 0 1 3 2l-1 5h6a2 2 0 0 1 2 2.3l-1.4 7A2 2 0 0 1 17.6 20H7',
  'thumb-down': 'M17 14V3h3v11zM17 14l-4 8a2 2 0 0 1-3-2l1-5H5a2 2 0 0 1-2-2.3l1.4-7A2 2 0 0 1 6.4 4H17',
  refresh: 'M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5',
  alert: 'M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z',
  info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2',
  repeat: 'M17 1l4 4-4 4M3 11V9a4 4 0 0 1 4-4h14M7 23l-4-4 4-4M21 13v2a4 4 0 0 1-4 4H3',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z',
  columns: 'M4 4h16v16H4zM9.3 4v16M14.7 4v16',
  square: 'M4 4h16v16H4z',
  filter: 'M22 3H2l8 9.5V19l4 2v-8.5z',
  more: 'M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM19 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM5 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  zap: 'M13 2 3 14h9l-1 8 10-12h-9z',
  window: 'M3 5h18v14H3zM3 9h18',
  task: 'M9 11l3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11',
  event: 'M12 22s7-6.3 7-12a7 7 0 1 0-14 0c0 5.7 7 12 7 12zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  brain: 'M9 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a2 2 0 0 0-3-2zM15 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1',
  sparkle: 'M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z',
  user: 'M20 21a8 8 0 1 0-16 0M12 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z',
  palette: 'M12 22a10 10 0 1 1 10-10c0 2.8-2.2 3-4 3h-2a2 2 0 0 0-1 3.7A2 2 0 0 1 12 22zM7.5 11a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM12 7a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM16.5 11a1 1 0 1 0 0-2 1 1 0 0 0 0 2z',
  memory: 'M4 4h16v12H4zM8 20h8M12 16v4',
  bookmark: 'M6 3h12v18l-6-4-6 4z',
  undo: 'M3 7v6h6M3 13a9 9 0 1 0 3-7.7L3 8',
  branch: 'M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 9a9 9 0 0 1-9 9',
  commit: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 12h6M15 12h6',
  folder: 'M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z',
  mail: 'M3 6h18v12H3zM3 7l9 6 9-6',
  wallet: 'M3 7a2 2 0 0 1 2-2h13v4M3 7v11a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2zM16 14.5h.01',
  upload: 'M12 16V4M7 9l5-5 5 5M4 16v4h16v-4',
  download: 'M12 4v12M7 11l5 5 5-5M4 16v4h16v-4',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12h.01',
  tag: 'M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8zM7.5 7.5h.01',
  flask: 'M9 3h6M10 3v6.5L4.6 18.4A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.4-2.6L14 9.5V3M7.5 15h9',
  code: 'M16 18l6-6-6-6M8 6l-6 6 6 6',
  'arrow-left': 'M19 12H5M12 19l-7-7 7-7',
  external: 'M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14 21 3',
  diff: 'M12 3v8M8 7h8M8 17h8M5 21h14a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2z',
  home: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  pulse: 'M2 12h4l3-8 4 16 3-8h6',
  host: 'M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01',
  shirt: 'M8.5 3.5L3.5 6.5l2 4 2-1V20.5h9V9.5l2 1 2-4-5-3a3.5 3.5 0 0 1-7 0z',
  pin: 'M12 17v5M9 4h6M10 4v6l-3 3v2h10v-2l-3-3V4',
  star: 'M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z',
  heart: 'M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z',
  camera: 'M4 8h3l2-3h6l2 3h3v11H4zM12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
  puzzle: 'M10 4a2 2 0 1 1 4 0v2h4v4h-2a2 2 0 1 0 0 4h2v4h-4v-2a2 2 0 1 0-4 0v2H6v-4H4a2 2 0 1 1 0-4h2V6h4z',
  offline: 'M2 2l20 20M8.5 16.5a5 5 0 0 1 7 0M5 13a10 10 0 0 1 5.2-2.8M19 13a10 10 0 0 0-2.4-1.7M12 20h.01',
  command: 'M9 6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3z',
  'eye-off': 'M3 3l18 18M10.6 6.1A10 10 0 0112 6c5 0 9 6 9 6a17 17 0 01-2.7 3.3M6.4 7.4C4.2 8.9 3 12 3 12s4 6 9 6c1.5 0 2.9-.4 4.1-1M9.9 9.9a3 3 0 004.2 4.2',
  link: 'M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1',
  trophy: 'M7 4h10v5a5 5 0 0 1-10 0zM7 6H4.5a2.5 2.5 0 0 0 0 5H7M17 6h2.5a2.5 2.5 0 0 1 0 5H17M12 14v4M8 21h8M9 18h6',
  flame: 'M12 22a7 7 0 0 0 7-7c0-4-3-6.5-4.5-10-1 2.5-2.2 3.6-3.5 4C10.5 7 10 5 10 2.5 7 4.5 5 8 5 11.5V15a7 7 0 0 0 7 7z',
  timer: 'M10 2h4M12 14l3-3M12 22a8 8 0 1 0 0-16 8 8 0 0 0 0 16z',
  hourglass: 'M6 2h12M6 22h12M7 2v4l5 6-5 6v4M17 2v4l-5 6 5 6v4',
  cart: 'M8 21a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM19 21a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM2 2h2l2.7 12.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L22 7H5.1',
  music: 'M9 18V5l12-2v13M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  plane: 'M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z',
  gift: 'M3 8h18v4H3zM12 8v13M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7M7.5 8a2.5 2.5 0 0 1 0-5C11 3 12 8 12 8s1-5 4.5-5a2.5 2.5 0 0 1 0 5',
  car: 'M5 11l1.6-4.4a2 2 0 0 1 1.9-1.3h7a2 2 0 0 1 1.9 1.3L19 11M5 11h14a2 2 0 0 1 2 2v4H3v-4a2 2 0 0 1 2-2zM5 17v2M19 17v2M7 14h.01M17 14h.01',
  swap: 'M8 3 4 7l4 4M4 7h16M16 21l4-4-4-4M20 17H4',
  'arrow-down': 'M12 5v14M19 12l-7 7-7-7',
  dots: 'M5 12h.01M12 12h.01M19 12h.01',
  bag: 'M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4zM3 6h18M16 10a4 4 0 0 1-8 0',
  cup: 'M5 9h11v6a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 10h2a2 2 0 0 1 0 5h-2M8 3v3M12 3v3',
  pizza: 'M12 21 3.5 6.5a17 17 0 0 1 17 0zM5 9.2a14 14 0 0 1 14 0M10.5 12.5h.01M13.5 14.5h.01',
  fish: 'M3 12c3-5 10-6 14-1l4-3v8l-4-3c-4 5-11 4-14-1zM7.5 11h.01',
  meat: 'M14.5 4a6 6 0 0 1 3 10.5c-2 1.7-5 1.2-7 2L7 20a1.8 1.8 0 1 1-3 .5 1.8 1.8 0 1 1 .5-3L8 14c.7-2 .2-4.5 1.5-7a6 6 0 0 1 5-3z',
  sandwich: 'M3 11c0-4 4-6 9-6s9 2 9 6zM3 11l3 2 3-2 3 2 3-2 3 2 3-2M3 15h18v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  egg: 'M12 3c3.5 0 6.5 5.5 6.5 10a6.5 6.5 0 0 1-13 0C5.5 8.5 8.5 3 12 3zM9 13a3 3 0 0 0 3 3',
  cake: 'M4 20h16v-7a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2zM4 15.5c2 1.5 3.3 1.5 5.3 0 2 1.5 3.4 1.5 5.4 0 2 1.5 3.3 1.5 5.3 0M12 11V7M12 4.5v.01',
  glass: 'M6 3h12l-1.5 16a2 2 0 0 1-2 2h-5a2 2 0 0 1-2-2zM6.7 10h10.6',
  bowl: 'M3 12h18a9 9 0 0 1-6 8H9a9 9 0 0 1-6-8zM8 8c0-2 2-2 2-4M13 8c0-2 2-2 2-4',
  apple: 'M12 8c-5-3-8 1-7 6 1 4 4 7 7 5 3 2 6-1 7-5 1-5-2-9-7-6zM12 8c0-2 1-4 3-5',
  leaf: 'M11 20A7 7 0 0 1 4 13c0-6 5-9 16-10-1 11-4 16-9 17zM4 21c3-5 6-8 10-10',
  snowflake: 'M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 2 3-2M9 20l3-2 3 2',
  mic: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3M8 22h8',
  'mic-off': 'M2 2l20 20M9 9v3a3 3 0 0 0 5.1 2.1M15 9.3V5a3 3 0 0 0-5.9-.7M17 16.9A7 7 0 0 1 5 12v-2M19 10v2a7 7 0 0 1-.1 1.2M12 19v3M8 22h8',
  volume: 'M11 5 6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14',
  waveform: 'M2 12h2M6 8v8M10 4v16M14 7v10M18 10v4M22 12h-2',
  umbrella: 'M22 12a10 10 0 0 0-20 0zM12 12v7a2 2 0 0 0 4 0M12 2v1',
  droplet: 'M12 2.7l5.7 5.6a8 8 0 1 1-11.3 0z',
  lock: 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4',
  phone: 'M7 2h10a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM11 18h2',
  tablet: 'M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM11 18h2',
  laptop: 'M5 5h14v10H5zM2 19h20',
  unlock: 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 7.8-1.2',
  'trend-down': 'M22 17l-8.5-8.5-5 5L2 7M16 17h6v-6',
  'trend-up': 'M22 7l-8.5 8.5-5-5L2 17M16 7h6v6',
  'check-circle': 'M22 11.1V12a10 10 0 1 1-5.9-9.1M22 4 12 14l-3-3',
  'x-circle': 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM15 9l-6 6M9 9l6 6',
  wrench: 'M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.8-3.8a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9z',
  book: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20V2H6.5A2.5 2.5 0 0 0 4 4.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5',
  'arrows-v': 'M8 3v18M4 7l4-4 4 4M16 21V3M12 17l4 4 4-4',
  dumbbell: 'M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11',
  coffee: 'M17 8h1a4 4 0 0 1 0 8h-1M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4zM6 2v3M10 2v3M14 2v3',
  'battery-low': 'M2 7h16v10H2zM22 11v2M6 11v2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  scissors: 'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12',
  smile: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01',
  frown: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM16 16s-1.5-2-4-2-4 2-4 2M9 9h.01M15 9h.01',
  meh: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM8 15h8M9 9h.01M15 9h.01',
  laugh: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM7 13a5 5 0 0 0 10 0zM9 9h.01M15 9h.01',
  'map-pin': 'M12 21s-7-6.2-7-11a7 7 0 1 1 14 0c0 4.8-7 11-7 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  pill: 'M10.5 20.5l10-10a4.95 4.95 0 1 0-7-7l-10 10a4.95 4.95 0 1 0 7 7zM8.5 8.5l7 7',
  drop: 'M12 21.5a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5S5 12.5 5 14.5a7 7 0 0 0 7 7z',
  history: 'M3 12a9 9 0 1 0 2.6-6.4L3 8M3 3v5h5M12 7v5l3 2',
  scale: 'M12 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM6.5 8h11a2 2 0 0 1 1.9 1.5l2.4 9A2 2 0 0 1 19.9 21H4.1a2 2 0 0 1-1.9-2.5l2.4-9A2 2 0 0 1 6.5 8z',
  note: 'M4 4h16v16H4zM8 9h8M8 13h8M8 17h5',
  cloud: 'M7 18a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6A3.8 3.8 0 0 1 17.5 18z',
  'cloud-sun': 'M8 2v1.5M3.2 4.2l1 1M1.5 9H3M12.8 4.2l-1 1M5.3 11.4A3.5 3.5 0 1 1 11 7.3M9 20a4 4 0 0 1-.5-8 5.5 5.5 0 0 1 10.4 1.4A3.4 3.4 0 0 1 18.5 20z',
  fog: 'M7 13a4.5 4.5 0 0 1 .4-9 6 6 0 0 1 10.4 3A3.5 3.5 0 0 1 18 13M4 17h16M6 21h12',
  drizzle: 'M7 15a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6A3.8 3.8 0 0 1 17.5 15M9 18v1M13 19v1M17 18v1',
  rain: 'M7 14a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6A3.8 3.8 0 0 1 17.5 14M8 17l-1 3M12 17l-1 3M16 17l-1 3',
  snow: 'M7 14a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6A3.8 3.8 0 0 1 17.5 14M8 18h.01M12 18h.01M16 18h.01M10 21h.01M14 21h.01',
  storm: 'M7 15a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6A3.8 3.8 0 0 1 17.5 15M13 12l-3 5h4l-3 5',
  wind: 'M3 8h10a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7',
  run: 'M13 4.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0M6 21l3.5-5 3 2.5V13l-2.5-2.5L13 8l2.5 3.5H19M9 9l2-1.5M10.5 16L8 12',
  briefcase: 'M4 7h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zM9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 13h18',
};

export class HxkIcon extends LitElement {
  static properties = { name: {}, size: { type: Number }, tone: {} };
  declare name: string;
  declare size: number;
  /** Intent colour: success | warning | danger | info | accent | muted; empty = inherit the text colour. */
  declare tone: string;
  static styles = css`:host { display: inline-flex; line-height: 0; vertical-align: -0.15em; } svg { fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }`;
  constructor() { super(); this.size = 16; this.name = ''; this.tone = ''; }
  render() {
    const d = ICONS[this.name] ?? ICONS['more'];
    const color = this.tone ? `color:${toneColor(this.tone)[0]}` : '';
    return html`<svg style=${color} width=${this.size} height=${this.size} viewBox="0 0 24 24" aria-hidden="true">${svg`<path d=${d}></path>`}</svg>`;
  }
}

export class HxkButton extends LitElement {
  static properties = { variant: { reflect: true }, icon: {}, disabled: { type: Boolean, reflect: true },
                        loading: { type: Boolean }, size: { reflect: true }, label: { attribute: 'aria-label' } };
  /** What the button does, for who listens: read again when it changes. */
  declare label: string;
  declare variant: 'default' | 'primary' | 'ghost' | 'danger';
  declare icon: string;
  declare disabled: boolean;
  declare loading: boolean;
  declare size: 'sm' | 'md' | 'lg';
  static styles = [tokens, css`
    :host { display: inline-flex; }
    button { font: inherit; font-weight: 500; display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
      border-radius: var(--radius-md); border: 1px solid var(--border-strong); background: var(--surface);
      color: var(--text); padding: 7px 12px; transition: background var(--dur-fast) var(--ease); white-space: nowrap;
      min-height: var(--tap, 0px); min-width: var(--tap, 0px); justify-content: center; }
    button:hover { background: var(--surface-2); }
    :host([variant=primary]) button { background: var(--accent); color: var(--accent-contrast); border-color: var(--accent); }
    :host([variant=primary]) button:hover { background: var(--accent-hover); }
    :host([variant=ghost]) button { background: transparent; border-color: transparent; color: var(--text-2); }
    :host([variant=ghost]) button:hover { background: var(--surface-2); }
    :host([variant=danger]) button { color: var(--danger); }
    :host([size=sm]) button { padding: 4px 8px; font-size: 13px; }
    :host([size=lg]) button { padding: 11px 18px; font-size: 15px; }
    :host([disabled]) button { opacity: .5; pointer-events: none; }
    button:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
  `];
  constructor() { super(); this.variant = 'default'; this.icon = ''; this.disabled = false; this.loading = false; this.size = 'md'; this.label = ''; }
  render() {
    const name = this.label || this.title || (this.textContent?.trim() ? '' : iconName(this.icon));
    return html`<button ?disabled=${this.disabled || this.loading} part="button" aria-label=${name || nothing} title=${this.title ? nothing : name && !this.textContent?.trim() ? name : nothing}>
      ${this.loading ? html`<hxk-icon class="spin" name="refresh"></hxk-icon>` : this.icon ? html`<hxk-icon name=${this.icon}></hxk-icon>` : nothing}
      <slot></slot></button>`;
  }
}

/** What an icon alone does, for the tooltip and for who listens to the page: used only when the button says nothing. */
function iconName(icon: string): string {
  switch (icon) {
    case 'trash': return tr('Delete');
    case 'edit': return tr('Edit');
    case 'x': return tr('Close');
    case 'chevron-left': return tr('Previous');
    case 'chevron-right': return tr('Next');
    case 'refresh': return tr('Refresh');
    case 'more': return tr('More');
    case 'star': return tr('Favourite');
    default: return '';
  }
}

export class HxkBadge extends LitElement {
  static properties = { tone: {} };
  declare tone: string;
  constructor() { super(); this.tone = 'neutral'; }
  static styles = css`:host { display: inline-flex; } span { font-size: 11.5px; font-weight: 600; padding: 2px 8px; border-radius: var(--radius-full); white-space: nowrap; }`;
  render() {
    const [fg, bg] = toneColor(this.tone);
    return html`<span style="color:${fg};background:${bg}"><slot></slot></span>`;
  }
}

/** Card with optional title/subtitle, header actions slot and click target. */
export class HxkCard extends LitElement {
  static properties = { heading: {}, subtitle: {}, clickable: { type: Boolean, reflect: true }, flush: { type: Boolean, reflect: true } };
  declare heading: string;
  declare subtitle: string;
  declare clickable: boolean;
  declare flush: boolean;
  constructor() { super(); this.heading = ''; this.subtitle = ''; this.clickable = false; this.flush = false; }
  static styles = [tokens, css`
    :host { display: block; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-lg);
      overflow: hidden; height: 100%; }
    :host([clickable]) { cursor: pointer; transition: border-color var(--dur-fast) var(--ease); }
    :host([clickable]:hover) { border-color: var(--border-strong); }
    header { display: flex; align-items: center; gap: 8px; padding: 12px 16px 0; }
    .t { font-weight: 600; font-size: 14px; } .s { color: var(--text-3); font-size: 12px; }
    .body { padding: 12px 16px 14px; } :host([flush]) .body { padding: 0; }
  `];
  render() {
    const head = this.heading || this.subtitle;
    return html`${head ? html`<header><div style="flex:1;min-width:0"><div class="t">${this.heading}</div>
        ${this.subtitle ? html`<div class="s">${this.subtitle}</div>` : nothing}</div><slot name="actions"></slot></header>` : nothing}
      <div class="body"><slot></slot></div>`;
  }
}

/** One entry of the list a tile opens: a plain text or {title, subtitle?}. */
export type StatListItem = string | { title: string; subtitle?: string };
/** KPI tiles: items [{label, value, unit?, delta?, tone?, hint?, list?, open?}].
 *  A tile that counts things opens them (dossier 2026-11-18-real-test-problems D): `list` shows the items in a panel
 *  under the tiles, `open` runs the plugin's own action (e.g. navigate to the page that lists them). */
export class HxkStat extends LitElement {
  static properties = { items: { attribute: false }, opened: { state: true } };
  declare items: Array<{ label: string; value: string | number; unit?: string; delta?: string; tone?: string; hint?: string;
                         list?: StatListItem[]; open?: () => void }>;
  declare opened: number;
  constructor() { super(); this.items = []; this.opened = -1; }
  static styles = [tokens, css`
    :host { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); }
    .tile { background: var(--surface-2); border-radius: var(--radius-md); padding: 10px 12px; text-align: left; border: 1px solid transparent;
      font: inherit; color: inherit; min-width: 0; }
    button.tile { cursor: pointer; position: relative; transition: border-color var(--dur, .15s), background var(--dur, .15s); }
    button.tile:hover { border-color: var(--border); background: var(--surface-3); }
    button.tile:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    button.tile[aria-expanded=true] { border-color: var(--accent); }
    .chev { position: absolute; top: 10px; right: 10px; color: var(--text-3); }
    .l { font-size: 12px; color: var(--text-3); padding-right: 16px; } .v { font-size: 22px; font-weight: 600; font-family: var(--font-serif); }
    .u { font-size: 13px; color: var(--text-3); margin-left: 3px; } .d { font-size: 12px; font-weight: 600; }
    .panel { grid-column: 1 / -1; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); padding: 10px 12px; }
    .ph { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
    .ph span { flex: 1; } .x { background: none; border: 0; color: var(--text-3); cursor: pointer; padding: 4px; border-radius: var(--radius-sm, 6px); }
    .x:hover { background: var(--surface-2); color: var(--text); }
    ul { list-style: none; margin: 0; padding: 0; max-height: 260px; overflow: auto; }
    li { padding: 6px 2px; border-top: 1px solid var(--border); font-size: 13.5px; } li:first-child { border-top: 0; }
    .sub { font-size: 12px; color: var(--text-3); } .empty { font-size: 13px; color: var(--text-3); }
  `];
  private pick(i: number) {
    const it = this.items[i];
    if (it.open) { it.open(); return; }
    this.opened = this.opened === i ? -1 : i;
  }
  render() {
    const tiles = this.items.map((i, n) => {
      const inner = html`<div class="l">${i.label}</div>
        <div><span class="v">${i.value}</span>${i.unit ? html`<span class="u">${tr(i.unit)}</span>` : nothing}</div>
        ${i.delta ? html`<div class="d" style="color:${toneColor(i.tone)[0]}">${i.delta}</div>` : nothing}`;
      return i.list || i.open
        ? html`<button class="tile" title=${i.hint ?? ''} aria-expanded=${i.list ? String(this.opened === n) : nothing}
              @click=${() => this.pick(n)}>${inner}<hxk-icon class="chev" name=${i.open ? 'chevron-right' : this.opened === n ? 'chevron-up' : 'chevron-down'} size="13"></hxk-icon></button>`
        : html`<div class="tile" title=${i.hint ?? ''}>${inner}</div>`;
    });
    const open = this.opened >= 0 ? this.items[this.opened] : undefined;
    return html`${tiles}${open?.list ? html`<div class="panel" role="region" aria-label=${open.label}>
      <div class="ph"><span>${open.label}</span><button class="x" aria-label=${tr('Close')} @click=${() => { this.opened = -1; }}><hxk-icon name="x" size="14"></hxk-icon></button></div>
      ${open.list.length ? html`<ul>${open.list.map(x => typeof x === 'string' ? html`<li>${x}</li>`
          : html`<li>${x.title}${x.subtitle ? html`<div class="sub">${x.subtitle}</div>` : nothing}</li>`)}</ul>`
        : html`<div class="empty">${tr('Nothing here yet')}</div>`}</div>` : nothing}`;
  }
}

/** The host of the page an element of the kit is on. */
export function hostOf(el: Element): HestiaHost | undefined {
  let at: Node | null = el;
  while (at) {
    const host = (at as { host?: unknown }).host;
    if (at instanceof Element && host && typeof (host as HestiaHost).api === 'function') return host as HestiaHost;
    at = at instanceof ShadowRoot ? at.host : at.parentNode;
  }
  return undefined;
}
/** What to say instead of «there is nothing» when it could not be read ('' = it was read). */
export function notRead(el: Element): '' | { heading: string; text: string } {
  const miss = hostOf(el)?.missing?.();
  return !miss ? '' : miss === 'offline' ? { heading: tr('You are offline'), text: tr('I have no copy of this here yet: I take it as soon as you are connected.') }
    : { heading: tr('I cannot read it right now'), text: tr('It does not answer: nothing is lost, I look again when you press.') };
}

/** Draws the element again when what the page could read changes. */
export class Reads implements ReactiveController {
  private off?: () => void;
  constructor(private el: ReactiveControllerHost & Element) { el.addController(this); }
  hostConnected() { this.off = hostOf(this.el)?.on('read', () => this.el.requestUpdate()); }
  hostDisconnected() { this.off?.(); }
}

/** Loading / empty / error / offline state with optional retry (event 'retry'). */
export class HxkState extends LitElement {
  private reads = new Reads(this);
  static properties = { kind: {}, text: {} };
  declare kind: 'loading' | 'empty' | 'error' | 'offline';
  declare text: string;
  constructor() { super(); this.kind = 'loading'; this.text = ''; }
  static styles = [tokens, css`
    :host { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 24px 12px;
      color: var(--text-3); text-align: center; font-size: 13px; min-height: 80px; }
    .spin { animation: spin 1s linear infinite; } @keyframes spin { to { transform: rotate(360deg); } }
  `];
  render() {
    const lost = this.kind === 'empty' && this.isConnected ? notRead(this) : '';
    if (lost) return html`<hxk-icon name="offline" size="20"></hxk-icon><div>${lost.heading}. ${lost.text}</div>
      <hxk-button size="sm" variant="ghost" icon="refresh" @click=${() => hostOf(this)?.readAgain?.()}>${tr("Try again")}</hxk-button>`;
    const def = { loading: tr('Loading…'), empty: tr('Nothing to show'), error: tr('Something went wrong'), offline: tr('Module not reachable') }[this.kind];
    const icon = { loading: 'refresh', empty: 'search', error: 'x', offline: 'offline' }[this.kind];
    return html`<hxk-icon name=${icon} size="20" class=${this.kind === 'loading' ? 'spin' : ''}></hxk-icon>
      <div>${this.text || def}</div>
      ${this.kind === 'error' || this.kind === 'offline'
        ? html`<hxk-button size="sm" variant="ghost" icon="refresh" @click=${() => this.dispatchEvent(new CustomEvent('retry', { bubbles: true, composed: true }))}>${tr("Try again")}</hxk-button>`
        : nothing}`;
  }
}

/** List of items [{id, title, subtitle?, meta?, badge?:{text,tone}, image?, icon?}] → event 'item-click' (detail = item). */
export class HxkList extends LitElement {
  static properties = { items: { attribute: false }, dense: { type: Boolean, reflect: true } };
  declare items: Array<{ id: string; title: string; subtitle?: string; meta?: string; badge?: { text: string; tone?: string }; image?: string; icon?: string }>;
  declare dense: boolean;
  constructor() { super(); this.items = []; this.dense = false; }
  static styles = [tokens, kitStyles, css`
    :host { display: flex; flex-direction: column; }
    .it { display: flex; align-items: center; gap: 10px; padding: 8px 6px; border-radius: var(--radius-md); cursor: pointer; }
    .it:hover { background: var(--surface-2); }
    .it:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
    :host([dense]) .it { padding: 5px 6px; }
    img { width: 40px; height: 40px; border-radius: var(--radius-sm); object-fit: cover; background: var(--surface-2); }
    .ic { width: 32px; height: 32px; border-radius: var(--radius-sm); display: grid; place-items: center; background: var(--surface-2); color: var(--text-2); }
    .t { font-weight: 500; } .meta { color: var(--text-3); font-size: 12px; white-space: nowrap; }
  `];
  private choose(item: unknown) { this.dispatchEvent(new CustomEvent('item-click', { detail: item, bubbles: true, composed: true })); }
  render() {
    return this.items.map(i => html`<div class="it" role="button" tabindex="0" @click=${() => this.choose(i)}
        @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this.choose(i); } }}>
      ${i.image ? html`<img src=${i.image} alt="" loading="lazy">` : i.icon ? html`<div class="ic"><hxk-icon name=${i.icon}></hxk-icon></div>` : nothing}
      <div class="grow"><div class="t truncate">${i.title}</div>${i.subtitle ? html`<div class="muted small truncate">${i.subtitle}</div>` : nothing}</div>
      ${i.badge ? html`<hxk-badge tone=${i.badge.tone ?? 'neutral'}>${i.badge.text}</hxk-badge>` : nothing}
      ${i.meta ? html`<span class="meta">${i.meta}</span>` : nothing}</div>`);
  }
}
