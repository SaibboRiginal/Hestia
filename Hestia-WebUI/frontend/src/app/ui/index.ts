/** Hestia UI kit — import from here: `import { ButtonComponent, ModalComponent } from '../../ui';` */
export * from './icon.component';
export * from './button.component';
export * from './basics';
export * from './secret.component';
export * from './overlays';
export * from './datetime';
export * from './diff';
export * from './markdown';
export * from './resize';
export * from './setting-link.component';
export * from './logo.component';
export * from './follow-scroll';

import { IconComponent } from './icon.component';
import { ButtonComponent } from './button.component';
import {
  BadgeComponent, EmptyStateComponent, FieldComponent, PageHeaderComponent, SegmentedComponent,
  SpinnerComponent, ToggleComponent,
} from './basics';
import { SecretComponent } from './secret.component';
import { MenuComponent, ModalComponent, PopoverComponent } from './overlays';

/** Everything a feature page usually needs: `imports: [...UI]`. */
export const UI = [
  IconComponent, ButtonComponent, BadgeComponent, SpinnerComponent, EmptyStateComponent, FieldComponent, SecretComponent,
  PageHeaderComponent, ToggleComponent, SegmentedComponent, ModalComponent, PopoverComponent, MenuComponent,
] as const;
