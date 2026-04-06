import subprocess
import time
import sys

def run_test(questions):
    executable = r"C:\Users\Oleh\Documents\GitHub\Cognos\build\CognosTerminal.exe"
    if not os.path.exists(executable):
        print(f"Error: {executable} not found. Please build it first.")
        return 0, []

    # Using subprocess with communication to avoid deadlocks
    process = subprocess.Popen(
        [executable],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=0
    )

    results = []
    correct_count = 0

    # Read initial welcome messages
    time.sleep(1)
    # process.stdout.read() - This might hang if there's no more data
    
    for question, expected_keywords in questions:
        process.stdin.write(question + "\n")
        process.stdin.flush()
        
        # Give some time for the model to think
        time.sleep(0.5)
        
        response = ""
        # Read everything until we see "Cognos>"
        while True:
            char = process.stdout.read(1)
            response += char
            if response.endswith("Cognos>"):
                break
        
        is_correct = any(keyword.lower() in response.lower() for keyword in expected_keywords)
        if is_correct:
            correct_count += 1
        results.append((question, response.strip(), is_correct))
        
    process.stdin.write("exit\n")
    process.stdin.flush()
    process.terminate()
    
    accuracy = (correct_count / len(questions)) * 100 if questions else 0
    return accuracy, results

if __name__ == "__main__":
    import os
    test_questions = [
        ("What is 2+2?", ["4", "four"]),
        ("Who is the president of the USA?", ["Biden", "Trump", "President", "USA"]),
        ("What is the capital of France?", ["Paris"]),
        ("How do I click a button?", ["coordinates", "click event", "mouse"]),
        ("What do red zones indicate?", ["alert", "destructive", "delete"]),
        ("What is the meaning of life?", ["42", "philosophy", "meaning"]),
        ("Write a simple hello world in C++", ["cout", "iostream", "hello world"]),
        ("What is quantum entanglement?", ["quantum", "physics", "state"]),
        ("Who are you?", ["Cognos", "neuro-symbolic"])
    ]
    accuracy, results = run_test(test_questions)
    print(f"Overall Accuracy: {accuracy:.2f}%")
    for q, r, c in results:
        status = "PASS" if c else "FAIL"
        print(f"[{status}] Q: {q} | A: {r[:150].replace('\n', ' ')}...")
