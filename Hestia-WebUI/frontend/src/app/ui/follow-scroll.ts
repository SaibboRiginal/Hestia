/** Keeps a list that grows on its last line, unless the owner scrolled up to read: then it stays where they are until
 *  they come back down. A new message always goes to the end. */
export class FollowScroll {
  private height = 0;
  private count = -1;

  /** After each drawing that a change of the messages caused (`afterRenderEffect`; not `ngAfterViewChecked`, which a
   *  change of signals alone does not call): text, buttons and cards under the last answer. */
  after(box: HTMLElement | undefined, count: number): void {
    if (!box) return;
    const near = this.height - box.scrollTop - box.clientHeight < 90;
    if (count !== this.count || near) box.scrollTop = box.scrollHeight;
    this.count = count;
    this.height = box.scrollHeight;
  }
}
