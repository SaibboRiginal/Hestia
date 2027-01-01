/**
 * <oracle-models> — page «Models» and the same step of the guided setup: the kit's ModelChoice on Oracle's doors
 * (`/api/ui/models/…`, core/services/model_choice.py).
 */
import { ModelChoice, tr } from '@hestia/webui-sdk';
import type { ChoiceService } from '@hestia/webui-sdk';
import { API } from './util';

export class OracleModels extends ModelChoice {
  protected get base() { return `${API}/models`; }
  protected get words() {
    return { kicker: tr('Models'), title: tr('Who does what, for me.'), sub: tr('The first of the list answers; if it is not there, the next one does.'),
      example: tr('for the code use Opus'), services: tr('The models come from here: cloud services, or programs on your computers.'),
      setup: tr('Which model I use for…'), add: tr('Add a model'), search: tr('Search a model'), none: tr('No model'), more: tr('Download another model') };
  }
  protected libraryOf(): ChoiceService[] { return this.services.filter(s => s.ready && s.type === 'ollama'); }
}
