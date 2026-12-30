"""guess        a game: guess the number"""
import random

from command import Command

Command(__doc__)
secret = random.randint(1, 100)
tries = 0
print("I am thinking of a number from 1 to 100.")
while True:
    try:
        guess = int(input("Your guess: "))
    except ValueError:
        print("Please type a number.")
        continue
    except EOFError:
        break
    tries += 1
    if guess < secret:
        print("Higher.")
    elif guess > secret:
        print("Lower.")
    else:
        print(f"Correct, in {tries} tries!")
        break
