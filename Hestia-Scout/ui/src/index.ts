/** Scout WebUI plugin: every element the manifest (app/ui_api.py) names. */
import { definePlugin } from '@hestia/webui-sdk';
import { ScoutListing } from './listing';
import { ScoutListings } from './listings';
import { ScoutMap } from './map';
import { ScoutPins } from './pins';
import { ScoutFavoritesWidget, ScoutKpiWidget, ScoutNewWidget, ScoutPricesWidget, ScoutStats } from './stats';
import { ScoutWish } from './wish';

definePlugin({
  'scout-map': ScoutMap,
  'scout-pins': ScoutPins,
  'scout-wish': ScoutWish,
  'scout-listings': ScoutListings,
  'scout-listing': ScoutListing,
  'scout-stats': ScoutStats,
  'scout-kpi-widget': ScoutKpiWidget,
  'scout-new-widget': ScoutNewWidget,
  'scout-favorites-widget': ScoutFavoritesWidget,
  'scout-prices-widget': ScoutPricesWidget,
});
