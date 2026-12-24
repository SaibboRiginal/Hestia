/** Keeps a list that grows on its last line, unless the owner scrolled up to read: then it stays where they are until
 *  they come back down. A new message always goes to the end. */
export class FollowScroll {
  private height = 0;
  private count = -1;
  private size = -1;

  /** After each drawing: `count` messages, `size` = length of the last one. */
  after(box: HTMLElement | undefined, count: number, size: number): void {
    if (!box || (count === this.count && size === this.size)) return;
    const near = this.height - box.scrollTop - box.clientHeight < 90;
    if (count !== this.count || near) box.scrollTop = box.scrollHeight;
    this.count = count;
    this.size = size;
    this.height = box.scrollHeight;
  }
}
