import 'react-toastify/dist/ReactToastify.css';
import { ToastContainer } from "react-toastify";

const Toast : React.FC = () => {

    const toastTheme = 'dark';

    return (
        <div className="print:hidden">
            <ToastContainer
                className="md:min-w-max"
                position="bottom-right"
                autoClose={5000}
                hideProgressBar={false}
                newestOnTop
                closeOnClick
                rtl={false}
                pauseOnFocusLoss
                draggable
                pauseOnHover
                theme={toastTheme}
            />
        </div>
    );
}

export default Toast;