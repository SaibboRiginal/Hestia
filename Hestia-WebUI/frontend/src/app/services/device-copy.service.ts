import { Injectable } from '@angular/core';
import { LocalCopy } from '../core/local-copy';

/** The copy of this device, one for the whole site. */
@Injectable({ providedIn: 'root' })
export class DeviceCopy extends LocalCopy {
  constructor() { super(); }
}
