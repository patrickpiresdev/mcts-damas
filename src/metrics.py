import csv
import os
import logging

class Storage:
    OUTPUT_DIR = f'data/'

    def __init__(self, filename: str, out_dir: str = None):
        if out_dir:
            self.OUTPUT_DIR += out_dir
        os.makedirs(self.OUTPUT_DIR, exist_ok=True)
        self.csv_file = os.path.join(self.OUTPUT_DIR, filename)
        self._buffer = []
        self._buffer_size = 100  # Write to CSV every 100 entries
    
    def insert(self, lines: list) -> None:
        """Add multiple lines at once for better performance"""
        self._buffer.extend(lines)
        if len(self._buffer) >= self._buffer_size:
            self._flush_buffer()
    
    def _flush_buffer(self) -> None:
        """Write buffered metrics to CSV"""
        if self._buffer:
            keys = self._buffer[0].keys()
            fieldnames = sorted(keys)

            file_exists = os.path.exists(self.csv_file)
            # Always open in append mode; write header only if file didn't exist
            with open(self.csv_file, 'a', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                if not file_exists:
                    writer.writeheader()
                for row in self._buffer:
                    writer.writerow({k: row.get(k, '') for k in fieldnames})

            self._buffer.clear()
    
    def finalize(self) -> None:
        """Ensure all buffered data is written"""
        self._flush_buffer()

class BranchesMetrifier:
    def __init__(self, experiment_id: int, game_id: int, team: int, dir_prefix: str = 'experiment_'):
        self.experiment_id = experiment_id
        self.game_id       = game_id
        self.team          = team
        self.ucb_storage   = Storage(
            filename=f'branches.csv',
            out_dir=f'{dir_prefix}{experiment_id}/game_{game_id}/'
        )

    def add(self, tree) -> None:
        """Record the branches explored from `tree`'s root, keyed by the ply the root
        sits on -- the index of the move about to be made. Every backend roots the
        tree on the game's own position, so this is the same index the game loop
        records for the ply."""
        ucb_metrics = [
            {
                'game_id': self.game_id,
                'team': self.team,
                'ply': tree.game.plies,
                'average_reward': child.average_reward(),
                'visits': child.visits,
                'parent_visits': tree.visits,
                'play': child.play
            }
            for child in tree.children
        ]

        self.ucb_storage.insert(ucb_metrics)
        self.ucb_storage.finalize()

class PlaysMetrifier:
    def __init__(self, experiment_id: int, game_id: int, base_dir='data', dir_prefix: str = 'experiment_'):
        self.plays_file = f'{base_dir}/{dir_prefix}{experiment_id}/game_{game_id}/plays.txt'
        os.makedirs(os.path.dirname(self.plays_file), exist_ok=True)

    def add(self, play: list[tuple]) -> None:
        """Add a play to the buffer."""
        with open(self.plays_file, 'a') as f:
            f.writelines(f"{play}\n")

    def read_plays(self) -> list[list[tuple]]:
        """Read the plays file and return a list of plays as lists of tuples."""
        if os.path.exists(self.plays_file):
            with open(self.plays_file, 'r') as f:
                return [eval(line.strip()) for line in f.readlines()]
        else:
            logging.warning(f"Plays file {self.plays_file} does not exist.")
            return []

class PlyTimesMetrifier:
    def __init__(self, experiment_id: int, game_id: int, dir_prefix: str = 'experiment_'):
        self.experiment_id = experiment_id
        self.game_id       = game_id
        self.storage       = Storage(
            filename='ply_times.csv',
            out_dir=f'{dir_prefix}{experiment_id}/game_{game_id}/'
        )

    def add(self, ply: int, team: str, seconds: float) -> None:
        """Record one ply's think-time, keyed by `ply` -- the index of the move the
        agent just chose, so a row lines up with the same-numbered `branches.csv`
        rows and with the replay's state index."""
        self.storage.insert([{
            'ply':     ply,
            'team':    team,
            'seconds': seconds,
        }])
        self.storage.finalize()


class ChinookAnalysisMetrifier:
    def __init__(self, experiment_id: int, game_id: int, dir_prefix: str = 'experiment_'):
        self.experiment_id = experiment_id
        self.game_id       = game_id
        self.storage       = Storage(
            filename='chinook_analysis.csv',
            out_dir=f'{dir_prefix}{experiment_id}/game_{game_id}/'
        )

    def add(self, ply: int, analysis: str) -> None:
        """Record Chinook's analysis text for one ply, keyed by `ply` -- the index of
        the move Chinook is making, so a row lines up with `ply_times.csv` and
        `branches.csv` and with the replay's state index."""
        self.storage.insert([{
            'ply':      ply,
            'analysis': analysis,
        }])
        self.storage.finalize()


class ExperimentStorage:
    def __init__(self, csv_filename: str = 'experiments.csv', dir_prefix: str = 'experiment_'):
        self.BASE_DIR = 'data/'
        self.EXPERIMENT_STORAGE_FILE = self.BASE_DIR + csv_filename
        self.dir_prefix = dir_prefix

    def read(self, experiment_id: int) -> dict:
        """Read all existing games for a given experiment ID."""
        experiment = None

        with open(self.EXPERIMENT_STORAGE_FILE, 'r', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if 'id' in row and row['id'] == str(experiment_id):
                    experiment = {k: (v if v is not None else '') for k, v in row.items()}

        return experiment

    def list_all(self) -> list[dict]:
        """Return a list of all experiments (each as a dict)."""
        experiments = []
        if not os.path.exists(self.EXPERIMENT_STORAGE_FILE):
            return experiments
        with open(self.EXPERIMENT_STORAGE_FILE, 'r', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                experiments.append({k: (v if v is not None else '') for k, v in row.items()})
        return experiments

    def list_not_started(self) -> list[dict]:
        """Return experiments whose status is exactly 'not_started' (case-insensitive)."""
        all_exps = self.list_all()
        result = []
        for row in all_exps:
            status = (row.get('status') or '').strip().lower()
            if status == 'not_started':
                result.append(row)
        return result

    def save_status(self, experiment_id: int, status: str) -> None:
        """Update an existing experiment by its ID with new status."""
        experiments = []
        experiment_id = str(experiment_id)
        with open(self.EXPERIMENT_STORAGE_FILE, 'r', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row['id'] == experiment_id:
                    row['status'] = status
                experiments.append(row)

        fieldnames = experiments[0].keys() if experiments else []
        with open(self.EXPERIMENT_STORAGE_FILE, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for exp in experiments:
                writer.writerow(exp)

    def save_game_status(self, experiment_id: int, game_id: int, status: str) -> None:
        """Update an existing game by its ID with new data."""
        status_file = os.path.join(self.BASE_DIR, f'{self.dir_prefix}{experiment_id}', f'game_{game_id}', 'status.txt')
        os.makedirs(os.path.dirname(status_file), exist_ok=True)
        with open(status_file, 'w') as f:
            f.writelines(status)
        
