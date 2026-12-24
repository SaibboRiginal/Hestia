/** Demeter («Nutrition») WebUI plugin: pages and widget declared in Hestia-Demeter/app/main.py (docs/work/2026-12-22-pages-redesign §3.11). */
import { definePlugin } from '@hestia/webui-sdk';
import { DemeterDiet, DemeterHistory, DemeterSupplements, DemeterWidget } from './more';
import { DemeterEat } from './eat';
import { DemeterToday } from './today';
import { DemeterWeek } from './week';
import { DemeterDish, DemeterMeal } from './windows';

definePlugin({ 'demeter-eat': DemeterEat, 'demeter-today': DemeterToday, 'demeter-week': DemeterWeek, 'demeter-meal': DemeterMeal, 'demeter-dish': DemeterDish,
  'demeter-diet': DemeterDiet, 'demeter-supplements': DemeterSupplements, 'demeter-history': DemeterHistory, 'demeter-widget': DemeterWidget });
