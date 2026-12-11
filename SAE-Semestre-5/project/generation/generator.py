
import copy
import numpy as np
import librosa
from math import sqrt, exp
from scipy.ndimage import maximum_filter1d, uniform_filter1d


####################################################################

#						SETTINGS

####################################################################

#You should be able to tweak those parameters without problem but I don't recommand it, as it can make the analyzing time longer.
#sr / n_fft_setting must stay an integer (22050 / 2205 = 10 Hz), and the audio must be loaded with the default sample rate of 22050.
n_fft_setting = 2205
hop_lenght_setting = 1102

MIN_HOLD_MS = 300
MIN_GAP_MS = 100
HOLD_GAP_FRAMES = 3
#Values set by generate_notes before every generation. Defaults only avoid a NameError if a function is called alone.
#Because of these globals, only one generation can run at a time.
difficulty = 40
maximum_notes_in_a_frame = 2
frequency_interval_between_two_indexes = 10
time_difference_between_frames = 0.05

#Percussion removal (HPSS). The first value is the smoothing in frames (about 0.75 s), the second in frequency bins.
#Do not use the librosa default (31, 31): with 50 ms frames it also removes short notes.
HPSS_KERNEL = (15, 31)
#Higher removes more percussion, but also weakens real notes.
HPSS_MARGIN = 2.0


####################################################################

#			CONVERTING AUDIO FILE TO NOTES LIST

####################################################################

#Getting the amplitude threshold that notes need to pass, this ensures the notes are audible and important within the melody.
def get_amplitude_threshold_list(spectrogramme, taken_frame_interval_lenght):
	avg_list = np.mean(spectrogramme, axis=0) *1.25
	global_avg = np.mean(spectrogramme)
	intensity_boost_list = uniform_filter1d(np.maximum((avg_list - global_avg)/10, 0.2), size=81, mode="nearest", origin=40) * 2.5
	
	max_list = np.max(spectrogramme, axis=0)
	size = 2 * taken_frame_interval_lenght + 1
	local_max = maximum_filter1d(max_list, size=49, mode="constant", cval=0)
	return local_max - 0.5 -(difficulty * 2 / 50) - intensity_boost_list



def determine_candidate_weight(spectrogramme, frame, candidate_frequency, tolerance = 5, tested_harmonics = 4):
	weight = 0
	wrong_harmonics = 1
	limit = len(spectrogramme)
	for multiplier in range(1, tested_harmonics + 2):
		
		if ((candidate_frequency * multiplier)//frequency_interval_between_two_indexes <= limit -2 - tolerance):
			if (spectrogramme[(candidate_frequency * multiplier)//frequency_interval_between_two_indexes][frame] <= 10):
				wrong_harmonics += 1
			else:
				for local_value_change in range(-tolerance, tolerance +1, 1):
					weight += spectrogramme[(candidate_frequency * multiplier)//frequency_interval_between_two_indexes + local_value_change][frame]
		
	return (weight * (1/wrong_harmonics))


#Determines the frequencies that might be notes within the selected frame.
def determine_candidates(spectrogramme, frame:int, threshold:int):
	candidate_list = []
	for index in range(5,len(spectrogramme) -5):
		amplitude = spectrogramme[index][frame]
		if (amplitude >= threshold and amplitude>spectrogramme[index-1][frame] and amplitude>spectrogramme[index+1][frame]):
			candidate_list.append(index*frequency_interval_between_two_indexes)
	
	return candidate_list


#Defines a list of numbers close to a multiple of the inserted value. It serves to detect harmonics and to not mistake them with regular notes.
def approximative_multiples(value:int):
	list_of_multiples = []
	for multiple in range(2, 5):
		for local_change in range(-3 * multiple, 3 * multiple + 1):
			list_of_multiples.append(value*multiple + local_change)
	
	return list_of_multiples
	
	
#We try to determine which candidates are actually notes
def determine_notes_in_frame(spectrogramme, frame:int, threshold, frames_since_last_note):
	candidate_frequency = determine_candidates(spectrogramme, frame,
    max(
        45,
        threshold + min(
            1.5 - (3 / (1 + exp((7 - difficulty/20) - frames_since_last_note))),
            ((7 - difficulty/20) - frames_since_last_note) / 2
        )
    )
)
	candidate_weights = []
	
	if (candidate_frequency == []):
		return []
		
	if (len(candidate_frequency) == 1):
		return [candidate_frequency[0]]
	
	possible_harmonics = set(approximative_multiples(candidate_frequency[-1]))
	
	for candidate_index in range(0, len(candidate_frequency)):
		current_weight = determine_candidate_weight(spectrogramme, frame, candidate_frequency[candidate_index])
		candidate_weights.append(current_weight)
		
		specific_harmonics = approximative_multiples(candidate_frequency[candidate_index])
		
		for element in specific_harmonics:
			possible_harmonics.add(element)
	
	candidate_frequency, candidate_weights = [list(x) for x in zip(*sorted(zip( candidate_frequency, candidate_weights), key=lambda x:x[1]))]
	notes_frequencies = [candidate_frequency[-1]]
	
	
	for candidate_index in range(len(candidate_frequency) - 2, max(len(candidate_frequency) - maximum_notes_in_a_frame, 0) - 1, -1):
		
		if (candidate_frequency[candidate_index] in possible_harmonics):
			candidate_weights[candidate_index] -= 300
			
		if (candidate_weights[candidate_index]>candidate_weights[-1] * (1.05-difficulty/400)):
			notes_frequencies.append(candidate_frequency[candidate_index])
	
	return notes_frequencies
	

#This seperates consecutives note presses. For exemple, if the frequency 440 is consistently high but spikes 3 times, this insures that the 3 notes presses are not counted as one
def separate_consecutives_note_presses(spectrogramme, liste_notes):
	
	returned_list = copy.deepcopy(liste_notes)
	
	
	for frame in range(0,len(liste_notes) -1):
		for frequency in liste_notes[frame]:
			
			if (frequency in liste_notes[frame+1]):
				
				weight_now = determine_candidate_weight(spectrogramme, frame, frequency)
				weight_next = determine_candidate_weight(spectrogramme, frame+1, frequency)
				
				if (weight_now * (1.2 - 0.01 * (20-difficulty/5)) < weight_next):
					returned_list[frame].remove(frequency)
	
	return returned_list
	

#Assembles every other function to get the notes list.
def determine_all_notes(spectrogramme):
	
	liste_notes = []
	frames_since_last_note = 0
	notes_in_frame = []
	threshold_list = get_amplitude_threshold_list(spectrogramme, 20)
	regression_rate = difficulty/100
	
	
	for frame in range(0, len(spectrogramme[0])):
		
		last_notes_in_frame = notes_in_frame
		notes_in_frame = determine_notes_in_frame(spectrogramme, frame, threshold_list[frame], frames_since_last_note)
		
		if (notes_in_frame == [] or notes_in_frame == last_notes_in_frame):
			frames_since_last_note+=1
		
		else:
			frames_since_last_note=frames_since_last_note * regression_rate
		
		liste_notes.append(notes_in_frame)

	liste_notes = separate_consecutives_note_presses(spectrogramme,liste_notes)
	
	return liste_notes



"""
The format of result is something like this:
result = [
[440],
[440, 360],
[440, 360],
[]
]
This means that the frequency 440 was played in the first frame, the frequencies 440 and 360 in the second and third frames, and no frequencies in the fourth frame.

The next function changes the format of result, to make it contain a dictionnary for each note. Each note has a duration, a time_ms at which it started and a duration.

Use the result variable or the note variable accoding to your needs. 
"""

def convert_note_detections_to_durations(liste_notes):
	
	notes = []
	
	ms = time_difference_between_frames * 1000
	active = {}
	
	for frame in range(len(liste_notes)):
		
		for freq in liste_notes[frame]:
			
			info = active.get(freq)
			
			if info is not None and frame - info["last"] <= HOLD_GAP_FRAMES:
				info["note"]["duration_ms"] = int(round((frame - info["start"]) * ms))
				info["last"] = frame
				
			else:
				note = {"id": len(notes), "frequency": freq,
					"time_ms": int(round(frame * ms)), "duration_ms": 0}
				notes.append(note)
				active[freq] = {"note": note, "start": frame, "last": frame}
				
	
	
	for note in notes:
		if note["duration_ms"] < MIN_HOLD_MS:
			note["duration_ms"] = 0
			
			
	return notes






#Attributes a column to the different notes. Tries to make it so notes don't overlap
def put_notes_in_columns(liste_notes, number_of_columns):
	
	notes = []
	
	stay_range = 10 - difficulty/10
	step_one_range = 50 - difficulty/5
	
	last_end = [-MIN_GAP_MS] * number_of_columns
	
	column = 2 % number_of_columns
	last_frequency = None
	
	no_changes_since = 0
	
	for note in sorted(liste_notes, key=lambda x: (x['time_ms'], x['frequency'])):
		
		time = note["time_ms"]
		
		if (last_frequency is not None):
			
			difference = (note["frequency"] - last_frequency) * (1 + 0.1 * no_changes_since)
			
			if (abs(difference) <= stay_range):
				no_changes_since += 1
				if (no_changes_since > 3):
					step = 1
					no_changes_since = 0
				else:
					step = 0
				
			elif (abs(difference) <= step_one_range):
				step = 1
				no_changes_since = 0
			else:
				step = 2
				no_changes_since = 0
			
			if (difference < 0):
				step = -step
			
			column = (column + step) % number_of_columns
		
		last_frequency = note["frequency"]
		
		for attempt in range(0, number_of_columns):
			
			if time >= last_end[column] + MIN_GAP_MS:
				
				notes.append({"id" : note["id"], 
					"column" : column,
					"time_ms": time,
					"duration_ms": note["duration_ms"],
					})
				
				last_end[column] = time + note["duration_ms"]
				break
			
			column = (column + 1) % number_of_columns
	
	return notes
	
	
	
def generate_notes(y, sr, diff):
    global difficulty, maximum_notes_in_a_frame
    global frequency_interval_between_two_indexes, time_difference_between_frames
    difficulty = diff
    maximum_notes_in_a_frame = max(round(diff / 20), 1)
    D = librosa.stft(y, n_fft=n_fft_setting, hop_length=hop_lenght_setting)
    magnitude = np.abs(D)
    harmonic, _ = librosa.decompose.hpss(magnitude, kernel_size=HPSS_KERNEL, margin=HPSS_MARGIN)
    S_db = librosa.amplitude_to_db(harmonic, ref=np.max(magnitude)) + 80
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft_setting)
    times = librosa.frames_to_time([0, 1], sr=sr, hop_length=hop_lenght_setting, n_fft=n_fft_setting)
    frequency_interval_between_two_indexes = int(freqs[1] - freqs[0])
    time_difference_between_frames = times[1] - times[0]
    result = determine_all_notes(S_db)
    return convert_note_detections_to_durations(result)
