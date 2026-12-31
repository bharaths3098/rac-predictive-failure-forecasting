import { ApplicationRef, ChangeDetectionStrategy, Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { LiveStore, Pred, rank, SHOW, Stat, Hist, Model } from '../../../shared/live';
import { MetricsReporter } from '../../../shared/metrics';
import { ChartComponent } from './chart';

@Component({
  selector: 'app-root',
  imports: [ChartComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './app.html',
})
export class App implements OnInit, OnDestroy {
  private appRef = inject(ApplicationRef);
  private store = new LiveStore();
  private rep = new MetricsReporter('angular');
  fleet = signal<Pred[]>([]);
  stats = signal<Stat[]>([]);
  history = signal<Hist[]>([]);
  alerts = signal<{ at: string; type: string; asset: string; level: string; risk: number }[]>([]);
  selected = signal<string | null>(null);
  model = signal<Model | null>(null);
  SHOW = SHOW;
  Math = Math;

  top = computed(() => this.fleet().slice(0, SHOW));
  nCrit = computed(() => this.fleet().filter((p) => p.alert === 'critical').length);
  nWarn = computed(() => this.fleet().filter((p) => p.alert === 'warn').length);
  mean = computed(() => (this.fleet().length ? this.fleet().reduce((s, p) => s + p.risk, 0) / this.fleet().length : 0));
  last = computed(() => (this.stats().length ? this.stats()[this.stats().length - 1] : null));
  riskSeries = computed(() => [{ name: 'risk', color: '#f85149', y: this.history().map((h) => h.risk), x: this.history().map((h) => h.cycle) }]);
  rulSeries = computed(() => [{ name: 'rul', color: '#58a6ff', y: this.history().map((h) => h.rul), x: this.history().map((h) => h.cycle) }]);
  rpsSeries = computed(() => [{ name: 'rps', color: '#ff7a3d', y: this.stats().map((s) => s.rps) }]);

  color(a: string) { return a === 'critical' ? 'var(--crit)' : a === 'warn' ? 'var(--warn)' : 'var(--ok)'; }

  ngOnInit() {
    this.store.onBatch = (updates) => {
      this.rep.beginBatch();
      this.fleet.set(rank(this.store.fleet));
      this.appRef.tick(); // apply the DOM update synchronously so that render time is measurable
      this.rep.endBatch(updates);
    };
    this.store.onSlow = () => {
      this.stats.set(this.store.stats); this.history.set(this.store.history); this.alerts.set(this.store.alerts); this.model.set(this.store.model);
    };
    this.store.start();
  }
  pick(id: string) { this.selected.set(id); this.store.select(id); }
  ngOnDestroy() { this.store.stop(); }
}
