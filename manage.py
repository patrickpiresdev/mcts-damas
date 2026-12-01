import sys
from src import tictactoe_informed_minimax as tttim
from src.mcts import experiment_executor

if __name__ == '__main__':
    program = sys.argv[1]
    if program == 'tttim':
        tttim.main()
    elif program == 'ee':
        experiment_executor.main()
    elif program == 'web':
        from src.web.app import create_app
        print('Games:   http://127.0.0.1:8000/games')
        print('Minimax: http://127.0.0.1:8000/minimax')
        create_app().run(port=8000)
