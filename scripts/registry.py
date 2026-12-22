"""Keeps one record per physical vehicle, however many track IDs or OCR misreads it produces."""
from collections import Counter

# Readings this close are treated as misreads of one plate...
SAME_PLATE_DISTANCE = 2
# ...and this close while one side is still unconfirmed...
WEAK_PLATE_DISTANCE = 3
# ...as long as they were seen within this many seconds of each other.
SAME_PLATE_WINDOW = 5.0
# A single differing character is accepted for longer, e.g. a vehicle that left and came back.
ONE_CHARACTER_WINDOW = 60.0
# One reading this confident confirms a plate; otherwise it takes three readings.
CONFIRM_SCORE = 0.9


def plate_distance(a, b):
    """Number of differing characters; formats can differ in length, and each extra one counts."""
    return sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))


def same_plate(distance, gap, confirmed):
    """Are two readings, `gap` seconds apart, likely the same plate?"""
    if distance <= 1:
        return distance == 0 or gap <= ONE_CHARACTER_WINDOW
    return gap <= SAME_PLATE_WINDOW and distance <= (SAME_PLATE_DISTANCE if confirmed else WEAK_PLATE_DISTANCE)


class Vehicle:
    def __init__(self, vehicle_id, now):
        self.id = vehicle_id
        self.readings = Counter()  # plate text -> sum of OCR scores
        self.best_scores = {}      # plate text -> best single OCR score
        self.types = Counter()     # vehicle type -> sum of detection scores
        self.reads = 0
        self.first_seen = self.last_seen = now
        self.crop = None           # image of the best reading
        self.crop_score = -1
        self.distinct = set()      # IDs of vehicles seen side by side with this one

    @property
    def text(self):
        """Vote on each character separately, so different misreads cancel each other out.

        Readings of another length (another format) first vote on the length.
        """
        lengths = Counter()
        for text, score in self.readings.items():
            lengths[len(text)] += score
        length = lengths.most_common(1)[0][0]
        votes = [Counter() for _ in range(length)]
        for text, score in self.readings.items():
            if len(text) != length:
                continue
            for position, character in zip(votes, text):
                position[character] += score
        return ''.join(position.most_common(1)[0][0] for position in votes)

    @property
    def score(self):
        return self.best_scores.get(self.text) or max(self.best_scores.values())

    @property
    def confirmed(self):
        """False while all we have is a stray weak reading, which is usually a misread."""
        return self.reads >= 3 or max(self.best_scores.values()) >= CONFIRM_SCORE

    @property
    def type(self):
        return self.types.most_common(1)[0][0] if self.types else None

    @property
    def settled(self):
        """True once more OCR is unlikely to change the answer."""
        return self.reads >= 8 and self.readings[self.text] > 0.5 * sum(self.readings.values())

    def add(self, text, score, crop, now):
        self.readings[text] += score
        self.best_scores[text] = max(score, self.best_scores.get(text, 0))
        self.reads += 1
        self.last_seen = now
        if score > self.crop_score:
            self.crop, self.crop_score = crop, score

    def absorb(self, other):
        self.readings.update(other.readings)
        for text, score in other.best_scores.items():
            self.best_scores[text] = max(score, self.best_scores.get(text, 0))
        self.types.update(other.types)
        self.reads += other.reads
        self.first_seen = min(self.first_seen, other.first_seen)
        self.last_seen = max(self.last_seen, other.last_seen)
        self.distinct |= other.distinct
        if other.crop_score > self.crop_score:
            self.crop, self.crop_score = other.crop, other.crop_score


class VehicleRegistry:
    def __init__(self):
        self.vehicles = {}
        self.by_track = {}
        self.changed = set()  # IDs added or updated since the last drain()
        self.removed = set()  # IDs merged away since the last drain()
        self._next_id = 1

    def get(self, track_id):
        return self.vehicles.get(self.by_track.get(track_id))

    def remove_track(self, track_id):
        """Withdraw an outdated rejected record when this track gains a valid confirmed plate."""
        record = self.get(track_id)
        if record is None:
            return
        del self.vehicles[record.id]
        self.by_track = {track: key for track, key in self.by_track.items() if key != record.id}
        self.changed.discard(record.id)
        self.removed.add(record.id)

    def mark_side_by_side(self, track_ids):
        """Plates visible in the same frame are different vehicles, even if they look alike."""
        visible = {self.by_track[t] for t in track_ids if t in self.by_track}
        for vehicle_id in visible:
            self.vehicles[vehicle_id].distinct |= visible - {vehicle_id}

    def observe(self, track_id, text, score, crop, now, visible_tracks=()):
        """Record one OCR reading. track_id is None for a plate with no vehicle around it."""
        vehicle = self.get(track_id)
        if vehicle and plate_distance(vehicle.text, text) > WEAK_PLATE_DISTANCE:
            match = self._find(text, now, exclude={vehicle.id})
            if match:
                vehicle = match  # the tracker jumped to another, already known vehicle
        others = {self.by_track[t] for t in visible_tracks if t != track_id and t in self.by_track}
        if vehicle is None:
            vehicle = self._find(text, now, exclude=others)
        if vehicle is None:
            vehicle = Vehicle(self._next_id, now)
            self._next_id += 1
            vehicle.distinct = others
            self.vehicles[vehicle.id] = vehicle

        vehicle.add(text, score, crop, now)
        if track_id is not None:
            self.by_track[track_id] = vehicle.id
        self.changed.add(vehicle.id)
        self._merge_into(vehicle)
        return vehicle

    def drain(self):
        """Return (changed confirmed vehicles, removed IDs) since the last call."""
        changed = [self.vehicles[i] for i in sorted(self.changed) if self.vehicles[i].confirmed]
        removed = sorted(self.removed)
        self.changed, self.removed = set(), set()
        return changed, removed

    def _find(self, text, now, exclude):
        best, best_distance = None, WEAK_PLATE_DISTANCE + 1
        for vehicle in self.vehicles.values():
            distance = plate_distance(vehicle.text, text)
            # An identical plate is the same vehicle no matter when or where it was seen
            if distance == 0:
                return vehicle
            if (vehicle.id not in exclude and distance < best_distance
                    and same_plate(distance, now - vehicle.last_seen, vehicle.confirmed)):
                best, best_distance = vehicle, distance
        return best

    def _merge_into(self, vehicle):
        """Merge vehicles whose plates converged to the same text after more readings."""
        for other in list(self.vehicles.values()):
            if other is vehicle:
                continue
            distance = plate_distance(other.text, vehicle.text)
            gap = max(vehicle.first_seen - other.last_seen, other.first_seen - vehicle.last_seen)
            close = (other.id not in vehicle.distinct
                     and same_plate(distance, gap, vehicle.confirmed and other.confirmed))
            if distance == 0 or close:
                vehicle.absorb(other)
                vehicle.distinct.discard(vehicle.id)
                del self.vehicles[other.id]
                self.changed.discard(other.id)
                self.removed.add(other.id)
                for track_id, vehicle_id in self.by_track.items():
                    if vehicle_id == other.id:
                        self.by_track[track_id] = vehicle.id
