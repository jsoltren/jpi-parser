import struct
import sys
import csv
import json
from collections import defaultdict

# Mapping: sensor_name -> (cfg_byte, cfg_bit, lo_byte, lo_bit, hi_byte, hi_bit)
SENSOR_CONFIG = {
    'E1': (0, 0, 0, 0, 6, 0),
    'E2': (0, 1, 0, 1, 6, 1),
    'E3': (0, 2, 0, 2, 6, 2),
    'E4': (0, 3, 0, 3, 6, 3),
    'E5': (0, 4, 0, 4, 6, 4),
    'E6': (0, 5, 0, 5, 6, 5),
    'E7': (0, 6, 3, 0, 7, 0),
    'E8': (0, 7, 3, 1, 7, 1),
    'E9': (0, 8, 3, 2, 7, 2),
    'C1': (1, 4, 1, 0, None, None),
    'C2': (1, 5, 1, 1, None, None),
    'C3': (1, 6, 1, 2, None, None),
    'C4': (1, 7, 1, 3, None, None),
    'C5': (1, 8, 1, 4, None, None),
    'C6': (1, 0, 1, 5, None, None),
    'C7': (1, 1, 3, 3, None, None),
    'C8': (1, 2, 3, 4, None, None),
    'C9': (1, 3, 3, 5, None, None),
    'RPM': (1, 10, 5, 1, 5, 2),
    'OLT': (1, 4, 1, 7, None, None),
    'MAP': (1, 14, 5, 0, None, None),
    'FF': (1, 11, 2, 7, None, None),
}

class JPIParser:
    def __init__(self, filepath):
        self.filepath = filepath
        self.data = None
        self.header_info = {}
        self.flights = []
        self.data_start = 0
        self.protocol_id = 1

    def load(self):
        with open(self.filepath, 'rb') as f:
            self.data = f.read()

        pos = self.data.find(b'$U')
        if pos == -1:
            raise ValueError(f"Could not find $U in {self.filepath}")

        self.header_info = {}
        self.flights = []
        self.data_start = 0

        while pos < len(self.data):
            star_pos = self.data.find(b'*', pos)
            if star_pos == -1: break
            body = self.data[pos:star_pos]
            body_clean = body.replace(b'\x00', b'')
            line_str = body_clean.decode('ascii', errors='ignore')
            parts = [p.strip() for p in line_str.split(',')]
            if not parts:
                pos = star_pos + 1
                continue
            tag = parts[0]
            if tag == '$U': self.header_info['tail'] = parts[1] if len(parts) > 1 else "Unknown"
            elif tag == '$A': self.header_info['limits'] = parts[1:]
            elif tag == '$F': self.header_info['fUnit'] = int(parts[1])
            elif tag == '$T':
                if len(parts) >= 7: self.header_info['time'] = parts[1:7]
            elif tag == '$C': pass
            elif tag == '$P':
                self.protocol_id = int(parts[1])
            elif tag == '$D':
                if len(parts) >= 3: self.flights.append({'id': int(parts[1]), 'size': int(parts[2])})
            elif tag == '$L':
                p = star_pos + 1
                while p < len(self.data) and self.data[p] not in (b'\r'[0], b'\n'[0]): p += 1
                if p < len(self.data) and self.data[p] == b'\r'[0]:
                    if p + 1 < len(self.data) and self.data[p+1] == b'\n'[0]: p += 2
                    else: p += 1
                self.data_start = p
                break
            p = star_pos + 1
            while p < len(self.data) and self.data[p] not in (b'\r'[0], b'\n'[0]): p += 1
            if p < len(self.data) and self.data[p] == b'\r'[0]:
                if p + 1 < len(self.data) and self.data[p+1] == b'\n'[0]: p += 2
                else: p += 1
            pos = p

    def parse(self, csv_path=None):
        self.load()
        if not self.flights: return []
        
        results = []
        p = self.data_start
        for flt in self.flights:
            flt_end = p + flt['size']
            if flt_end > len(self.data): break
            
            if p + 29 > flt_end:
                p = flt_end
                continue
            
            header_cfg = [struct.unpack('>H', self.data[p+i*2:p+i*2+2])[0] for i in range(5)]
            header_chk = self.data[p+28]
            if (sum(self.data[p:p+28]) + header_chk) & 0xFF != 0:
                p = flt_end
                continue
            p += 29

            scale_dict = {}
            f_unit = self.header_info.get('fUnit', 1)
            for s_name, cfg in SENSOR_CONFIG.items():
                scale = 1.0
                if s_name == 'FF':
                    scale = 10.0 if f_unit == 0 else 1.0
                elif s_name == 'MAP':
                    scale = 10.0
                elif s_name == 'RPM':
                    scale = 1.0 
                scale_dict[s_name] = scale

            running_totals = defaultdict(lambda: 240.0)
            running_totals['HP'] = 0.0
            running_totals['LAT'] = 0.0
            running_totals['LNG'] = 0.0

            sensor_stats = defaultdict(lambda: {'sum': 0.0, 'sum_sq': 0.0, 'count': 0})
            pair_stats = defaultdict(lambda: {'sum_prod': 0.0, 'sum_x': 0.0, 'sum_y': 0.0, 'sum_x2': 0.0, 'sum_y2': 0.0, 'count': 0})

            slot_to_name = {}
            for s_name, cfg in SENSOR_CONFIG.items():
                cfg_b, cfg_bit, lo_b, lo_bit, hi_b, hi_bit = cfg
                if cfg_b < 5 and (header_cfg[cfg_b] >> cfg_bit) & 1:
                    slot_to_name[(lo_b, lo_bit)] = s_name
                    if hi_b is not None: slot_to_name[(hi_b, hi_bit)] = s_name

            flight_raw_data = []
            csv_file = None
            if csv_path:
                csv_file = open(csv_path, 'w', newline='')

            while p < flt_end:
                if p + 4 > flt_end: break
                w1 = struct.unpack('>H', self.data[p:p+2])[0]
                w2 = struct.unpack('>H', self.data[p+2:p+4])[0]
                p += 4
                if w1 != w2: break
                num7 = self.data[p]
                p += 1
                if num7 > 0:
                    continue

                ctl_indices = []
                for i in range(16):
                    if (w1 >> i) & 1: ctl_indices.append(i)
                
                ctl_bytes = [0] * 16
                for idx, i in enumerate(ctl_indices):
                    if p >= flt_end: break
                    ctl_bytes[i] = self.data[p]
                    p += 1
                
                sgn_values = {}
                for i in ctl_indices:
                    if i == 6 or i == 7: continue
                    if p >= flt_end: break
                    sgn_values[i] = self.data[p]
                    p += 1
                
                record_sensor_values = {}
                for i in ctl_indices:
                    if i == 6 or i == 7: continue
                    ctl_val = ctl_bytes[i]
                    mask = 1
                    for j in range(8):
                        if (ctl_val & mask) == 0:
                            mask <<= 1
                            continue
                        if p >= flt_end: break
                        val = self.data[p]
                        p += 1
                        
                        multiplier = 1
                        sign_mask = mask
                        if i == 5 and j in (2, 4):
                            multiplier = 256
                            sign_mask //= 2
                        elif i in (6, 7):
                            multiplier = 256
                        elif i == 10 and j in (1, 2):
                            multiplier = 256
                            sign_mask *= 32
                        elif i in (9, 12):
                            if j in (4, 5):
                                multiplier = 256
                                sign_mask //= 16
                            elif j == 7:
                                multiplier = 256
                        elif i in (13, 14) and j in (4, 5, 6):
                            multiplier = 256
                            sign_mask //= 16
                        
                        is_negative = False
                        if i in sgn_values:
                            if (sgn_values[i] & sign_mask) != 0:
                                is_negative = True
                        elif i == 6:
                            if 0 in sgn_values and (sgn_values[0] & sign_mask) != 0:
                                is_negative = True
                        elif i == 7:
                            if 3 in sgn_values and (sgn_values[3] & sign_mask) != 0:
                                is_negative = True
                        
                        delta = -(val * multiplier) if is_negative else (val * multiplier)
                        
                        if (i, j) in slot_to_name:
                            s_name = slot_to_name[(i, j)]
                            running_totals[s_name] += delta
                            record_sensor_values[s_name] = running_totals[s_name] / scale_dict[s_name]
                        
                        mask <<= 1
                    
                if p < flt_end: p += 1
                
                for s_name, val in record_sensor_values.items():
                    sensor_stats[s_name]['sum'] += val
                    sensor_stats[s_name]['sum_sq'] += val * val
                    sensor_stats[s_name]['count'] += 1
                
                for i in range(1, 10):
                    e_name = f'E{i}'
                    c_name = f'C{i}'
                    if e_name in record_sensor_values and c_name in record_sensor_values:
                        pair_key = f"{e_name}_{c_name}"
                        v_e = record_sensor_values[e_name]
                        v_c = record_sensor_values[c_name]
                        pair_stats[pair_key]['sum_prod'] += v_e * v_c
                        pair_stats[pair_key]['sum_x'] += v_e
                        pair_stats[pair_key]['sum_y'] += v_c
                        pair_stats[pair_key]['sum_x2'] += v_e * v_e
                        pair_stats[pair_key]['sum_y2'] += v_c * v_c
                        pair_stats[pair_key]['count'] += 1

                if 'RPM' in record_sensor_values:
                    v_rpm = record_sensor_values['RPM']
                    for s_name, v_s in record_sensor_values.items():
                        if s_name != 'RPM':
                            pair_key = f"RPM_{s_name}"
                            pair_stats[pair_key]['sum_prod'] += v_rpm * v_s
                            pair_stats[pair_key]['sum_x'] += v_rpm
                            pair_stats[pair_key]['sum_y'] += v_s
                            pair_stats[pair_key]['sum_x2'] += v_rpm * v_rpm
                            pair_stats[pair_key]['sum_y2'] += v_s * v_s
                            pair_stats[pair_key]['count'] += 1

                if csv_path:
                    flight_raw_data.append(record_sensor_values)

            if csv_path and flight_raw_data:
                all_sensors = set()
                for row in flight_raw_data:
                    all_sensors.update(row.keys())
                sorted_sensors = sorted(list(all_sensors))
                csv_writer = csv.DictWriter(csv_file, fieldnames=sorted_sensors)
                csv_writer.writeheader()
                csv_writer.writerows(flight_raw_data)
                csv_file.close()

            results.append({
                'id': flt['id'],
                'sensor_stats': {k: dict(v) for k, v in sensor_stats.items()},
                'pair_stats': {k: dict(v) for k, v in pair_stats.items()}
            })
        return results

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python parse_jpi_v5.py <file> [--csv <output_path>]")
    else:
        parser = JPIParser(sys.argv[1])
        csv_out = None
        if "--csv" in sys.argv:
            idx = sys.argv.index("--csv")
            if idx + 1 < len(sys.argv):
                csv_out = sys.argv[idx+1]
        try:
            res = parser.parse(csv_path=csv_out)
            if res:
                import json
                print(json.dumps(res, indent=2))
            else:
                print("No data.")
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"Error: {e}")
