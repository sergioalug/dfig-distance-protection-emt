"""Experimental instrumentation of direction and timing; not a commercial model."""
import numpy as np


def runs(mask):
    d = np.diff(np.r_[False, np.asarray(mask, bool), False].astype(np.int8))
    return np.flatnonzero(d == 1), np.flatnonzero(d == -1)


def timer(mask, fs, delay_s, qualify=8):
    """Reproduces the original convention: qualify + round(delay*fs) consecutive samples.

    The expiry occurs at the last required sample. Each False resets;
    there is no accumulation across excursions. Does not represent output latching.
    """
    if fs <= 0 or delay_s < 0 or qualify < 1:
        raise ValueError('Invalid timer settings')
    a, b = runs(mask)
    required = qualify + int(round(delay_s * fs))
    expired = a[(b-a) >= required] + required - 1
    return dict(first=int(expired[0]) if len(expired) else None,
                expirations=expired, starts=a, ends=b,
                max_s=float(np.max(b-a)/fs) if len(a) else 0.0,
                required=required)


def directions(v, i, memory, angle, cycles, onset, mode,
               memory_cycles=3.0, voltage_floor=0.10, current_floor=0.02,
               samples_per_cycle=32):
    """legacy keeps the comparator; bounded/instant require Vpol >= 10% of pre-fault.

    The threshold is a sensitivity parameter, NOT a recommended setting. The memory
    received comes from the original emulator. No frequency tracking is introduced.
    Without a fault start the present voltage is used, as in the original.
    """
    v, i = np.asarray(v), np.asarray(i)
    if mode not in ('legacy', 'bounded', 'instant'):
        raise ValueError(mode)
    if onset is None:
        pol = v
    elif mode == 'legacy':
        pol = memory
    elif mode == 'bounded':
        pol = np.where(cycles < onset + memory_cycles, memory, v)
    else:
        pol = v
    score = np.cos(np.angle(pol) - np.angle(i) - angle)
    if mode == 'legacy':
        return score > 0, np.isfinite(pol) & np.isfinite(i), score
    if onset is None:
        ref = v[:samples_per_cycle*3]
    else:
        ref = v[(cycles >= onset-2) & (cycles < onset)]
    ref = np.abs(ref[np.isfinite(ref)])
    baseline = float(np.median(ref)) if len(ref) else np.nan
    valid = (np.isfinite(pol) & np.isfinite(i) & (np.abs(i) > current_floor)
             & (np.abs(pol) > max(1e-12, voltage_floor*baseline)))
    if not np.isfinite(baseline) or baseline <= 1e-12:
        valid[:] = False
    return (score > 0) & valid, valid, score


def summarize(geometry, forward, valid, block, fs, delay_s, qualify=8):
    """[loop, sample] matrices cropped to a window; reset at the boundaries.

    Stages geometry -> direction -> PSB. Reports element expiries,
    not the first global trip order nor actual breaker opening.
    """
    g, f, valid = map(lambda x: np.asarray(x, bool), (geometry, forward, valid))
    if g.ndim != 2 or g.shape != f.shape or f.shape != valid.shape:
        raise ValueError('Expected matching [loop,sample] masks')
    block = np.asarray(block, bool)
    if len(block) != g.shape[1]:
        raise ValueError('PSB shape mismatch')
    d = g & f
    out = {'geometry_max_s': timer(g.any(axis=0),fs,delay_s,qualify)['max_s'],
           'geometry_samples':int(g.any(axis=0).sum()),
           'direction_rejected_samples':int((g.any(axis=0) & ~d.any(axis=0)).sum()),
           'invalid_polarization_samples':int((g & ~valid).any(axis=0).sum()),
           'psb_rejected_samples':int((d.any(axis=0) & block).sum())}
    for psb in (False,True):
        m = d & (~block if psb else np.ones(len(block),bool))
        suffix = 'psb' if psb else 'plain'
        common = timer(m.any(axis=0),fs,delay_s,qualify)
        separate = [timer(x,fs,delay_s,qualify) for x in m]
        firsts = [x['first'] for x in separate if x['first'] is not None]
        out.update({f'{suffix}_union_max_s':common['max_s'],
                    f'{suffix}_loop_max_s':max(x['max_s'] for x in separate),
                    f'{suffix}_union_first':common['first'],
                    f'{suffix}_loop_first':min(firsts) if firsts else None,
                    f'{suffix}_union_expirations':len(common['expirations']),
                    f'{suffix}_union_starts':len(common['starts'])})
        # Reset causes count excursions, not samples. More than one cause may apply.
        ends=common['ends'][common['ends'] < m.shape[1]]
        out[f'{suffix}_reset_geometry']=int((~g.any(axis=0)[ends]).sum())
        out[f'{suffix}_reset_direction']=int((g.any(axis=0)[ends] & ~d.any(axis=0)[ends]).sum())
        out[f'{suffix}_reset_psb']=int((d.any(axis=0)[ends] & block[ends]).sum()) if psb else 0
        out[f'{suffix}_active_at_boundary']=bool(m.any(axis=0)[-1]) if m.shape[1] else False
    return out
