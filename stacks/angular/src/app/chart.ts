import { ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, input, signal } from '@angular/core';
import { lineChart, Series } from '../../../shared/geometry';

@Component({
  selector: 'app-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg [attr.width]="width()" [attr.height]="height()">
      @for (t of g().yTicks; track $index) {
        <line class="grid" [attr.x1]="g().left" [attr.x2]="g().right" [attr.y1]="t.y" [attr.y2]="t.y" stroke="#29313d" />
        <text [attr.x]="g().left - 4" [attr.y]="t.y + 3" text-anchor="end">{{ t.label }}</text>
      }
      @for (t of g().xTicks; track $index) {
        <text [attr.x]="t.x" [attr.y]="g().bottom + 14" text-anchor="middle">{{ t.label }}</text>
      }
      @if (g().thresholdY !== null) {
        <line [attr.x1]="g().left" [attr.x2]="g().right" [attr.y1]="g().thresholdY" [attr.y2]="g().thresholdY" stroke="#e3a008" stroke-dasharray="4 3" />
      }
      @for (s of series(); track $index) {
        <path [attr.d]="g().paths[$index]" fill="none" [attr.stroke]="s.color" stroke-width="1.6" />
      }
    </svg>
  `,
})
export class ChartComponent {
  series = input.required<Series[]>();
  height = input(120);
  yMin = input<number | undefined>(undefined);
  yMax = input<number | undefined>(undefined);
  threshold = input<number | undefined>(undefined);
  width = signal(300);
  g = computed(() => lineChart(this.series(), this.width(), this.height(), { yMin: this.yMin(), yMax: this.yMax(), threshold: this.threshold() }));

  constructor() {
    const el = inject(ElementRef).nativeElement as HTMLElement;
    el.style.display = 'block';
    effect((onCleanup) => {
      const ro = new ResizeObserver(([e]) => this.width.set(Math.round(e.contentRect.width)));
      ro.observe(el);
      onCleanup(() => ro.disconnect());
    });
  }
}
